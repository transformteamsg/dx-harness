#!/usr/bin/env python3
"""
review-prepass.py - the fixed-rule steps of a dx-code-review run on GitHub.

`prepare` writes the request metadata, the thread sets, the paths left after
`REVIEW.md` and the default skips, the review defaults after `REVIEW.md`
overrides them, and the path triage to one JSON file, and prints it. The default
skips leave out each lockfile, which only the Security facet reads, and each
file that `.gitattributes` marks generated or vendored or that is a snapshot. It also
writes the evidence bundle: the diff of the remaining paths, the diff of the
lockfiles, and `REVIEW.md`, the root manifests, and
each remaining path at the head commit, which the facets and verification read
instead of fetching them again. A failed bundle fetch records the error in
`bundle.error` and does not stop the review. `cap-nits`
reads the candidates as a JSON array on stdin and prints the kept and
held-back nits in rank order, under the nit cap that `prepare` recorded. The
rules come from `procedures/review-defaults.md`.

Usage:
  python3 scripts/review-prepass.py prepare --repo <owner>/<repo> --number <n> [--out <file>]
  python3 scripts/review-prepass.py cap-nits --prepass <file>

Exit codes:
  0  printed the result
  2  a `gh` call outside the bundle failed, `REVIEW.md` or `.gitattributes` at
     the head commit is not a file,
     `REVIEW.md` overrides a default with a value that is not valid, or the
     defaults file is missing or incomplete. The error names the command and
     its output, the section and the value, or the file. The review stops
  3  bad input: an argument, or the candidates on stdin
"""

import argparse
import base64
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile

DEFAULTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "procedures", "review-defaults.md")
SKILL_MARKER = "code-review"
# "Part of #12" links an issue that closingIssuesReferences omits.
ISSUE_REF = re.compile(r"(?:^|[\s(])#\d+\b|/issues/\d+\b")
CITATION = re.compile(r"\S+:\d+")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
# "- None" or "- Directories: None" sets an empty list.
NONE_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:[^:`]*:\s*)?none\.?\s*$", re.IGNORECASE)
BACKTICKED = re.compile(r"`([^`]+)`")
WHOLE_NUMBER = re.compile(r"[0-9]+")
OVERRIDES_HEADING = "review defaults"
SECTIONS = (
    "test files", "markdown files", "test plan headings", "nit cap",
    "lockfiles", "generated files", "snapshot files",
)
# A section whose lines name either directories or file name globs.
DIRS_AND_NAMES = {
    "test files": ("test_dirs", "test_names"),
    "snapshot files": ("snapshot_dirs", "snapshot_names"),
}
DIFF_SECTION = re.compile(r"(?m)^(?=diff --git )")

MANIFESTS = ["package.json", "go.mod", "requirements.txt", "Gemfile"]
# Keeps one file query well under GitHub's GraphQL node limit.
BLOBS_PER_QUERY = 100

THREADS_QUERY = """
query($owner: String!, $repo: String!, $number: Int!) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      reviewThreads(first: 100) {
        nodes {
          id
          isResolved
          comments(first: 1) {
            nodes {
              body path originalLine
              reactionGroups { content users { totalCount } }
            }
          }
        }
      }
    }
  }
}"""


class Stop(Exception):
    pass


def gh(args):
    command = ["gh", *args]
    try:
        run = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError:
        raise Stop("command not found: gh")
    if run.returncode != 0:
        output = (run.stderr or run.stdout).strip()
        raise Stop(f"command failed: {' '.join(command)}\n{output}")
    return run.stdout


def gh_json(args):
    out = gh(args)
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        raise Stop(f"command returned no JSON: gh {' '.join(args)}\n{out[:500]}")


def read_root_file(owner, repo, head_sha, name):
    # A missing file returns None; any other failed read stops the review.
    command = ["gh", "api", f"repos/{owner}/{repo}/contents/{name}?ref={head_sha}"]
    try:
        run = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError:
        raise Stop("command not found: gh")
    if run.returncode != 0:
        output = (run.stderr or run.stdout).strip()
        if "(HTTP 404)" in output:
            return None
        raise Stop(f"command failed: {' '.join(command)}\n{output}")
    data = json.loads(run.stdout)
    if not isinstance(data, dict) or data.get("type") != "file":
        raise Stop(f"{name} at {head_sha} is not a file: {' '.join(command)}")
    return base64.b64decode(data.get("content", "")).decode("utf-8")


def sections(text):
    found, fenced = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        heading = HEADING.match(line)
        if heading:
            found.append((heading.group(2), len(heading.group(1)), []))
        elif found and LIST_ITEM.match(line):
            values = [v.strip() for v in BACKTICKED.findall(line) if v.strip()]
            if values or NONE_ITEM.match(line):
                found[-1][2].append((line, values))
    return found


def skip_rules(text):
    # A subsection of a skip section holds skip rules too.
    rules, depth = [], None
    for heading, level, items in sections(text):
        if depth is not None and level <= depth:
            depth = None
        if depth is None and "skip" in heading.lower():
            depth = level
        if depth is not None:
            rules.extend(v for _, values in items for v in values)
    return rules


class BadValue(Exception):
    def __init__(self, value, reason):
        super().__init__(reason)
        self.value, self.reason = value, reason


def no_slash(value, what):
    if "/" in value:
        raise BadValue(value, f"a {what} matches one name, not a path")
    return value


def section_values(name, items):
    # Each line names its list, so an override replaces only that list.
    if name in DIRS_AND_NAMES:
        dirs_key, names_key = DIRS_AND_NAMES[name]
        lists = {}
        for line, found in items:
            if "director" in line.lower():
                lists.setdefault(dirs_key, []).extend(no_slash(v.rstrip("/"), "directory") for v in found)
            else:
                lists.setdefault(names_key, []).extend(no_slash(v, "file name glob") for v in found)
        return lists
    values = [v for _, found in items for v in found]
    if name == "markdown files":
        return {"markdown": [no_slash(v, "file name glob") for v in values]}
    if name == "lockfiles":
        return {"lockfiles": [no_slash(v, "file name glob") for v in values]}
    if name == "generated files":
        return {"generated": values}
    if name == "test plan headings":
        return {"test_plan": [v.lower() for v in values]}
    if not values:
        raise BadValue("None", "the nit cap takes a whole number from 0 up")
    if len(values) != 1:
        raise BadValue(", ".join(values), "the nit cap takes one value")
    if not WHOLE_NUMBER.fullmatch(values[0]):
        raise BadValue(values[0], "the nit cap takes a whole number from 0 up")
    return {"nit_cap": int(values[0])}


def load_defaults(path):
    # A missing section stops the review rather than running triage with no rule.
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as error:
        raise Stop(f"cannot read the review defaults: {error}")
    by_name = {heading.strip().lower(): items for heading, _, items in sections(text)}
    defaults = {key: [] for keys in DIRS_AND_NAMES.values() for key in keys}
    for name in SECTIONS:
        items = by_name.get(name)
        if not items:
            raise Stop(f"the review defaults in {path} have no values under `## {name}`")
        try:
            defaults.update(section_values(name, items))
        except BadValue as bad:
            raise Stop(f"the review defaults in {path} set `## {name}` to `{bad.value}`: {bad.reason}")
    return defaults


def override_sections(text):
    # Each heading under a `Review defaults` heading, at any depth, is one override.
    found, depth = [], None
    for heading, level, items in sections(text):
        if depth is not None and level <= depth:
            depth = None
        if depth is None:
            if heading.strip().lower() == OVERRIDES_HEADING:
                depth = level
            continue
        found.append((heading.strip(), items))
    return found


def apply_overrides(defaults, review_md):
    effective, unknown = dict(defaults), []
    for heading, items in override_sections(review_md or ""):
        name = heading.lower()
        if name not in SECTIONS:
            unknown.append(heading)
            continue
        if not items:
            raise Stop(f"REVIEW.md sets `{heading}` under `Review defaults` with no value in backticks and no `None` item")
        try:
            effective.update(section_values(name, items))
        except BadValue as bad:
            raise Stop(f"REVIEW.md sets `{heading}` under `Review defaults` to `{bad.value}`: {bad.reason}")
    return effective, unknown


def glob_regex(pattern):
    anchored = "/" in pattern.rstrip("/")
    body = pattern.lstrip("/")
    if body.endswith("/"):
        body += "**"
    out, i = [], 0
    while i < len(body):
        if body.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif body.startswith("**", i):
            out.append(".*")
            i += 2
        elif body[i] == "*":
            out.append("[^/]*")
            i += 1
        elif body[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(body[i]))
            i += 1
    prefix = "" if anchored else "(?:.*/)?"
    return re.compile(f"^{prefix}{''.join(out)}$")


def apply_skips(paths, rules):
    compiled = [(rule, glob_regex(rule)) for rule in rules]
    remaining, skipped = [], []
    for path in paths:
        rule = next((r for r, rx in compiled if rx.match(path)), None)
        if rule is None:
            remaining.append(path)
        else:
            skipped.append({"path": path, "rule": rule})
    return remaining, skipped


def attribute_rules(text):
    # Git ignores a negated pattern, and applies a pattern that ends in `/` to
    # the directory only, never to the files under it.
    rules = []
    for line in (text or "").splitlines():
        parts = line.split()
        if not parts or parts[0].startswith(("#", "[attr]", "!")) or parts[0].endswith("/"):
            continue
        states = {}
        for attribute in parts[1:]:
            if attribute.startswith(("-", "!")):
                states[attribute[1:]] = False
            else:
                name, _, value = attribute.partition("=")
                states[name] = value.lower() != "false"
        rules.append((glob_regex(parts[0]), states))
    return rules


def marked_attribute(path, rules, attributes):
    # The last line that matches the path decides each attribute.
    states = {}
    for regex, line_states in rules:
        if regex.match(path):
            states.update(line_states)
    return next((a for a in attributes if states.get(a)), None)


def matching_glob(path, globs):
    name = path.rsplit("/", 1)[-1]
    return next((g for g in globs if fnmatch.fnmatchcase(name, g)), None)


def name_matches(path, globs):
    return matching_glob(path, globs) is not None


def dir_or_name_rule(path, dirs, names):
    directory = next((d for d in path.split("/")[:-1] if d in dirs), None)
    return directory or matching_glob(path, names)


def is_test_file(path, defaults):
    return dir_or_name_rule(path, defaults["test_dirs"], defaults["test_names"]) is not None


def apply_default_skips(paths, defaults, rules):
    # A lockfile goes to the Security facet even where .gitattributes marks it
    # generated: a lockfile change can add a malicious package.
    remaining, security_only, skipped = [], [], []
    for path in paths:
        lockfile = matching_glob(path, defaults["lockfiles"])
        attribute = marked_attribute(path, rules, defaults["generated"])
        snapshot = dir_or_name_rule(path, defaults["snapshot_dirs"], defaults["snapshot_names"])
        if lockfile:
            security_only.append({"path": path, "rule": lockfile})
        elif attribute:
            skipped.append({"path": path, "section": "Generated files", "rule": attribute})
        elif snapshot:
            skipped.append({"path": path, "section": "Snapshot files", "rule": snapshot})
        else:
            remaining.append(path)
    return remaining, security_only, skipped


def has_test_plan(body, defaults):
    for line in (body or "").splitlines():
        lead = re.match(r"^\s*(?:#{1,6}\s+|\*\*)\s*(.*)", line)
        if lead and any(lead.group(1).lower().startswith(n) for n in defaults["test_plan"]):
            return True
    return False


def triage(remaining, security_only, body, closing, defaults):
    reasons = {}
    contract = []
    if remaining and (closing or ISSUE_REF.search(body or "")):
        contract.append("the request links an issue")
    if remaining and has_test_plan(body, defaults):
        contract.append("the body has a test plan section")
    if any(is_test_file(p, defaults) for p in remaining):
        contract.append("a path is a test file")
    if contract:
        reasons["Contract"] = "; ".join(contract)
    if remaining:
        reasons["Correctness"] = "a path remains"
    code = [p for p in remaining if not name_matches(p, defaults["markdown"])]
    if code:
        reasons["Security"] = "a path is not Markdown"
        reasons["Quality"] = "a path is not Markdown"
    elif security_only:
        reasons["Security"] = "a path is a lockfile"
    return {"selected": list(reasons), "reasons": reasons}


def thread_sets(nodes):
    all_open, open_skill, skill_threads = [], [], 0
    up = down = 0
    for node in nodes:
        comments = node.get("comments", {}).get("nodes") or [{}]
        first = comments[0]
        body = first.get("body") or ""
        entry = {"id": node["id"], "path": first.get("path"), "originalLine": first.get("originalLine"), "body": body}
        is_skill = SKILL_MARKER in body
        if not node.get("isResolved"):
            all_open.append(entry)
            if is_skill:
                open_skill.append(entry)
        if is_skill:
            skill_threads += 1
            for group in first.get("reactionGroups") or []:
                count = (group.get("users") or {}).get("totalCount", 0)
                if group.get("content") == "THUMBS_UP":
                    up += count
                elif group.get("content") == "THUMBS_DOWN":
                    down += count
    return {
        "all_open": all_open,
        "open_skill": open_skill,
        "any_skill_count": skill_threads,
        "re_review": skill_threads > 0,
        "feedback": {"skill_threads": skill_threads, "thumbs_up": up, "thumbs_down": down},
    }


def prepare(owner, repo, number, defaults):
    meta = gh_json([
        "pr", "view", str(number), "--repo", f"{owner}/{repo}", "--json",
        "number,headRefName,headRefOid,baseRefName,title,body,closingIssuesReferences,files",
    ])
    head_sha = meta["headRefOid"]
    threads = gh_json([
        "api", "graphql", "-f", f"query={THREADS_QUERY}",
        "-f", f"owner={owner}", "-f", f"repo={repo}", "-F", f"number={number}",
    ])
    nodes = threads["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
    review_md = read_root_file(owner, repo, head_sha, "REVIEW.md")
    rules = skip_rules(review_md) if review_md is not None else []
    defaults, unknown = apply_overrides(defaults, review_md)
    attributes = attribute_rules(read_root_file(owner, repo, head_sha, ".gitattributes"))
    paths = [f["path"] for f in meta.get("files") or []]
    after_rules, skipped = apply_skips(paths, rules)
    remaining, security_only, default_skipped = apply_default_skips(after_rules, defaults, attributes)
    closing = [i["number"] for i in meta.get("closingIssuesReferences") or []]
    return {
        "forge": "github",
        "owner": owner,
        "repo": repo,
        "number": meta["number"],
        "head_sha": head_sha,
        "head_ref": meta["headRefName"],
        "base_ref": meta["baseRefName"],
        "title": meta["title"],
        "closing_issues": closing,
        "threads": thread_sets(nodes),
        "review_md": {"present": review_md is not None, "skip_rules": rules, "unknown_overrides": unknown},
        "defaults": defaults,
        "paths": {
            "all": paths,
            "remaining": remaining,
            "skipped": skipped,
            "default_skipped": default_skipped,
            "security_only": security_only,
        },
        "every_path_skipped": bool(paths) and not remaining and not security_only,
        "triage": triage(remaining, security_only, meta.get("body"), closing, defaults),
        "bundle": bundle(owner, repo, number, head_sha, paths, remaining, security_only, review_md),
    }


def fetch_blobs(owner, repo, head_sha, paths):
    found = {}
    for start in range(0, len(paths), BLOBS_PER_QUERY):
        chunk = paths[start:start + BLOBS_PER_QUERY]
        aliases = [f"f{start + i}" for i in range(len(chunk))]
        variables = "".join(f", ${a}: String!" for a in aliases)
        fields = " ".join(
            f"{a}: object(expression: ${a}) {{ __typename ... on Blob {{ isBinary isTruncated text }} }}"
            for a in aliases
        )
        query = f"query($owner: String!, $repo: String!{variables}) {{ repository(owner: $owner, name: $repo) {{ {fields} }} }}"
        args = ["api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"repo={repo}"]
        for alias, path in zip(aliases, chunk):
            args += ["-f", f"{alias}={head_sha}:{path}"]
        repository = (gh_json(args).get("data") or {}).get("repository") or {}
        for alias, path in zip(aliases, chunk):
            found[path] = repository.get(alias)
    return found


def diff_sections(diff, paths):
    # A section whose header names no known path keeps path None, so the
    # facets still review it.
    found = []
    for section in DIFF_SECTION.split(diff):
        if not section:
            continue
        header = section.split("\n", 1)[0]
        path = next((p for p in paths if header.endswith((f" b/{p}", f' "b/{p}"'))), None)
        found.append((path, section))
    return found


def write_bundle(owner, repo, number, head_sha, paths, remaining, security_only, review_md, bundle_dir):
    index = {
        "index": os.path.join(bundle_dir, "index.json"),
        "head_sha": head_sha,
        "error": None,
        "diff": os.path.join(bundle_dir, "diff.patch"),
        "lockfile_diff": None,
        "files": {},
        "absent": [],
        "not_held": [],
    }
    sections = diff_sections(gh(["pr", "diff", str(number), "--repo", f"{owner}/{repo}"]), paths)
    reviewed = set(remaining)
    lockfiles = {entry["path"] for entry in security_only}
    with open(index["diff"], "w", encoding="utf-8") as f:
        f.write("".join(s for p, s in sections if p is None or p in reviewed))
    if lockfiles:
        index["lockfile_diff"] = os.path.join(bundle_dir, "lockfile-diff.patch")
        with open(index["lockfile_diff"], "w", encoding="utf-8") as f:
            f.write("".join(s for p, s in sections if p in lockfiles))
    wanted = [p for p in dict.fromkeys([*remaining, *MANIFESTS]) if p != "REVIEW.md"]
    blobs = fetch_blobs(owner, repo, head_sha, wanted)
    if review_md is None:
        index["absent"].append("REVIEW.md")
    else:
        blobs["REVIEW.md"] = {"__typename": "Blob", "isBinary": False, "isTruncated": False, "text": review_md}
    root = os.path.realpath(os.path.join(bundle_dir, "files"))
    for path, blob in blobs.items():
        target = os.path.realpath(os.path.join(root, path))
        if blob is None:
            index["absent"].append(path)
        elif blob.get("__typename") != "Blob":
            index["not_held"].append({"path": path, "reason": "not a file at the head commit"})
        elif blob.get("isBinary") or blob.get("isTruncated") or blob.get("text") is None:
            index["not_held"].append({"path": path, "reason": "binary or too large for the file query"})
        elif not target.startswith(root + os.sep):
            index["not_held"].append({"path": path, "reason": "the path leaves the bundle directory"})
        else:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(blob["text"])
            index["files"][path] = target
    with open(index["index"], "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2)
    return index


def bundle(owner, repo, number, head_sha, paths, remaining, security_only, review_md):
    # A facet fetches its own evidence when the bundle has an error, so a
    # failure here costs tokens, not the review.
    bundle_dir = tempfile.mkdtemp(prefix="review-bundle-")
    try:
        return write_bundle(owner, repo, number, head_sha, paths, remaining, security_only, review_md, bundle_dir)
    except (Stop, OSError) as error:
        return {"error": str(error)}


def is_nit(candidate):
    return "nit" in str(candidate.get("severity", "")).lower()


def cites(candidate):
    return bool(CITATION.search(str(candidate.get("evidence") or "")))


def cap_nits(candidates, prepass, nit_cap):
    nit_cap = (prepass.get("defaults") or {}).get("nit_cap", nit_cap)
    order = {p: i for i, p in enumerate(prepass["paths"]["all"])}
    nits = [
        (i, c) for i, c in enumerate(candidates)
        if is_nit(c) and not c.get("missing_test")
    ]

    def rank(item):
        i, c = item
        line = c.get("line")
        line = line if isinstance(line, int) else 0
        return (0 if cites(c) else 1, order.get(c.get("file"), len(order)), line, i)

    ranked = [i for i, _ in sorted(nits, key=rank)]
    re_review = prepass["threads"]["re_review"]
    keep = 0 if re_review else nit_cap
    return {
        "re_review": re_review,
        "nits": len(ranked),
        "kept": ranked[:keep],
        "held_back": ranked[keep:],
        "held_back_count": len(ranked[keep:]),
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--repo", required=True, help="owner/repo")
    prep.add_argument("--number", required=True, type=int)
    prep.add_argument("--out", help="the JSON file to write; a new temporary file if omitted")
    cap = sub.add_parser("cap-nits")
    cap.add_argument("--prepass", required=True, help="the JSON file that prepare wrote")
    for command in (prep, cap):
        command.add_argument("--defaults", default=DEFAULTS, help="the review defaults file")
    args = p.parse_args(argv)
    try:
        defaults = load_defaults(args.defaults)
    except Stop as stop:
        print(f"error: {stop}", file=sys.stderr)
        return 2

    if args.command == "prepare":
        owner, _, repo = args.repo.partition("/")
        if not owner or not repo:
            print(f"error: --repo takes <owner>/<repo>, not {args.repo}", file=sys.stderr)
            return 3
        try:
            result = prepare(owner, repo, args.number, defaults)
        except Stop as stop:
            print(f"error: {stop}", file=sys.stderr)
            return 2
        out = args.out
        if not out:
            fd, out = tempfile.mkstemp(prefix="review-prepass-", suffix=".json")
            os.close(fd)
        result["file"] = out
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        print(json.dumps(result, separators=(",", ":")))
        return 0

    try:
        with open(args.prepass, encoding="utf-8") as f:
            prepass = json.load(f)
        candidates = json.load(sys.stdin)
    except (OSError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 3
    if not isinstance(candidates, list):
        print("error: stdin must hold a JSON array of candidates", file=sys.stderr)
        return 3
    print(json.dumps(cap_nits(candidates, prepass, defaults["nit_cap"]), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
