#!/usr/bin/env python3
"""
review-prepass.py - the fixed-rule steps of a dx-code-review run on GitHub.

`prepare` writes the request metadata, the thread sets, the paths left after
`REVIEW.md` and the default skips, the review defaults after `REVIEW.md`
overrides them, and the path triage to one JSON file, and prints it. The default
skips leave out each lockfile, which only the Security facet reads, and each
snapshot file. It also
writes the evidence bundle: the diff of the remaining paths, the diff of the
lockfiles, and `REVIEW.md`, the root manifests, and
each remaining path at the head commit, which the facets and verification read
instead of fetching them again. A failed bundle fetch records the error in
`bundle.error` and does not stop the review. Where the newest summary comment
records a head commit that is in the history of the current head, the bundle's
`diff` holds only the commits after it, plus the files of the open skill
threads, and `full_diff` holds the whole diff. `--full` turns that off. It
records in `one_pass` whether the request is small and low-risk: its changed
lines after the skips are under the line limit, and no path matches a
high-risk rule. It records in `ci` the checklist items that a `CI coverage` section of
`REVIEW.md` names, with the state of each named check from `gh pr checks`.
A failed checks call covers no item and does not stop the review. `cap-nits`
reads the candidates as a JSON array on stdin and prints the kept and
held-back nits in rank order, under the nit cap that `prepare` recorded. The
rules come from `procedures/review-defaults.md`.

Usage:
  python3 scripts/review-prepass.py prepare --repo <owner>/<repo> --number <n> [--full] [--out <file>]
  python3 scripts/review-prepass.py cap-nits --prepass <file>

Exit codes:
  0  printed the result
  2  a `gh` call outside the bundle failed, `REVIEW.md` at the head commit is not a file,
     `REVIEW.md` overrides a default with a value that is not valid, or the
     defaults file is missing or incomplete. The error names the command and
     its output, the section and the value, or the file. The review stops
  3  bad input: an argument, or the candidates on stdin
"""

import argparse
import base64
import fnmatch
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

HARNESS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DEFAULTS = os.path.join(HARNESS, "procedures", "review-defaults.md")
ANGLE_REFERENCES = os.path.join(HARNESS, "skills", "engineering", "dx-code-review-*", "references", "*-angle*.md")
ANGLE_HEADING = re.compile(r"^###\s+(.+?)\s*$")
CHECKLIST_ITEM = re.compile(r"^- \*\*(.+?):\*\*")
CI_HEADING = "ci coverage"
NO_CHECKS = "no checks reported"
SKILL_MARKER = "code-review"
SUMMARY_MARKER = "dx-code-review ·"
# The line anchor leaves out a marker that a reply quotes with "> ".
HEAD_MARKER = re.compile(r"(?m)^<!-- dx-code-review head: ([0-9a-f]{6,40}) -->[ \t]*$")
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
    "lockfiles", "snapshot files", "line limit", "high-risk paths",
)
# A section whose lines name one of two lists: a line that holds the marker
# replaces the first list, and any other line replaces the second.
TWO_LISTS = {
    "test files": ("director", "test_dirs", "test_names"),
    "snapshot files": ("director", "snapshot_dirs", "snapshot_names"),
    "high-risk paths": ("word", "high_risk_words", "high_risk_globs"),
}
WHOLE_NUMBERS = {"nit cap": "nit_cap", "line limit": "line_limit"}
# A capital letter after a lower-case letter starts a word, so `LoginForm`
# holds `login`, and `OAuthToken` holds `auth`.
PATH_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
DIFF_SECTION = re.compile(r"(?m)^(?=diff --git )")

MANIFESTS = ["package.json", "go.mod", "requirements.txt", "Gemfile"]
# Keeps one file query well under GitHub's GraphQL node limit.
BLOBS_PER_QUERY = 100

THREADS_QUERY = """
query($owner: String!, $repo: String!, $number: Int!) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      comments(last: 100) { nodes { body } }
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


def items_under(text, opens):
    # A subsection of a matching section belongs to it.
    found, depth = [], None
    for heading, level, items in sections(text):
        if depth is not None and level <= depth:
            depth = None
        if depth is None and opens(heading.strip().lower()):
            depth = level
        if depth is not None:
            found.extend(values for _, values in items)
    return found


def skip_rules(text):
    return [v for values in items_under(text, lambda h: "skip" in h) for v in values]


def checklist_items(pattern=ANGLE_REFERENCES):
    found = {}
    for path in sorted(glob.glob(pattern)):
        facet = os.path.basename(os.path.dirname(os.path.dirname(path))).removeprefix("dx-code-review-").capitalize()
        angle = None
        with open(path, encoding="utf-8") as f:
            for line in f:
                heading = ANGLE_HEADING.match(line)
                if heading:
                    angle = heading.group(1)
                    continue
                item = CHECKLIST_ITEM.match(line)
                if item and angle:
                    found[item.group(1).lower()] = {"item": item.group(1), "facet": facet, "angle": angle}
    return found


def read_checks(owner, repo, number):
    # gh exits 1 with "no checks reported" on a request that has no checks, and
    # can exit 1 or 8 on a failed or pending check with the list still printed.
    command = ["gh", "pr", "checks", str(number), "--repo", f"{owner}/{repo}", "--json", "name,bucket"]
    try:
        run = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError:
        return "unread", [], "command not found: gh"
    try:
        listed = json.loads(run.stdout)
    except json.JSONDecodeError:
        listed = None
    if isinstance(listed, list):
        return ("listed" if listed else "none"), listed, None
    output = (run.stderr or run.stdout).strip()
    if NO_CHECKS in output:
        return "none", [], None
    return "unread", [], f"command failed: {' '.join(command)}\n{output}"


def check_status(buckets):
    # A check that ran more than once counts as failed if any run failed, and
    # waits on any run still pending. Skipped and cancelled runs checked nothing.
    if not buckets:
        return "not_run"
    for bucket, status in (("fail", "failed"), ("pending", "pending"), ("pass", "passed")):
        if bucket in buckets:
            return status
    return "not_run"


def ci_coverage(review_md, checks_state, listed, error, known):
    result = {
        "checks": checks_state, "error": error,
        "covered": [], "failed": [], "pending": [], "not_run": [], "unknown_items": [],
    }
    declared = {}
    for values in items_under(review_md or "", lambda h: h == CI_HEADING):
        if len(values) < 2:
            continue
        check, names = values[0], values[1:]
        for name in names:
            item = known.get(name.lower())
            if item is None:
                result["unknown_items"].append({"check": check, "item": name})
            elif item not in declared.setdefault(check, []):
                declared[check].append(item)
    if checks_state != "listed":
        return result
    buckets = {}
    for entry in listed:
        buckets.setdefault(entry.get("name"), set()).add(entry.get("bucket"))
    statuses = {check: check_status(buckets.get(check, set())) for check in declared}
    covered = set()
    for check, items in declared.items():
        if statuses[check] != "passed":
            continue
        for item in items:
            if item["item"] not in covered:
                covered.add(item["item"])
                result["covered"].append({**item, "check": check})
    for check, items in declared.items():
        status = statuses[check]
        if status == "failed":
            result["failed"].append({"check": check, "items": [i for i in items if i["item"] not in covered]})
        elif status in ("pending", "not_run"):
            result[status].append(check)
    return result


class BadValue(Exception):
    def __init__(self, value, reason):
        super().__init__(reason)
        self.value, self.reason = value, reason


def no_slash(value, what):
    if "/" in value:
        raise BadValue(value, f"a {what} matches one name, not a path")
    return value


def list_value(key, value):
    if key.endswith("_dirs"):
        return no_slash(value.rstrip("/"), "directory")
    if key == "high_risk_words":
        return no_slash(value, "word").lower()
    if key == "high_risk_globs":
        return value
    return no_slash(value, "file name glob")


def section_values(name, items):
    # Each line names its list, so an override replaces only that list.
    if name in TWO_LISTS:
        marker, first_key, second_key = TWO_LISTS[name]
        lists = {}
        for line, found in items:
            key = first_key if marker in line.lower() else second_key
            lists.setdefault(key, []).extend(list_value(key, v) for v in found)
        return lists
    values = [v for _, found in items for v in found]
    if name == "markdown files":
        return {"markdown": [no_slash(v, "file name glob") for v in values]}
    if name == "lockfiles":
        return {"lockfiles": [no_slash(v, "file name glob") for v in values]}
    if name == "test plan headings":
        return {"test_plan": [v.lower() for v in values]}
    if not values:
        raise BadValue("None", f"the {name} takes a whole number from 0 up")
    if len(values) != 1:
        raise BadValue(", ".join(values), f"the {name} takes one value")
    if not WHOLE_NUMBER.fullmatch(values[0]):
        raise BadValue(values[0], f"the {name} takes a whole number from 0 up")
    return {WHOLE_NUMBERS[name]: int(values[0])}


def load_defaults(path):
    # A missing section stops the review rather than running triage with no rule.
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as error:
        raise Stop(f"cannot read the review defaults: {error}")
    by_name = {heading.strip().lower(): items for heading, _, items in sections(text)}
    defaults = {key: [] for _, *keys in TWO_LISTS.values() for key in keys}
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


def apply_default_skips(paths, defaults):
    # A lockfile still goes to the Security facet: a lockfile change can add a
    # malicious package.
    remaining, security_only, skipped = [], [], []
    for path in paths:
        lockfile = matching_glob(path, defaults["lockfiles"])
        snapshot = dir_or_name_rule(path, defaults["snapshot_dirs"], defaults["snapshot_names"])
        if lockfile:
            security_only.append({"path": path, "rule": lockfile})
        elif snapshot:
            skipped.append({"path": path, "section": "Snapshot files", "rule": snapshot})
        else:
            remaining.append(path)
    return remaining, security_only, skipped


def high_risk_rule(path, defaults):
    words = set(defaults["high_risk_words"])
    found = (w.lower() for segment in path.split("/") for w in PATH_WORD.findall(segment))
    word = next((w for w in found if w in words), None)
    return word or next((g for g in defaults["high_risk_globs"] if glob_regex(g).match(path)), None)


def one_pass(files, remaining, security_only, defaults):
    # A lockfile adds no lines to the count, but its path can still be high-risk.
    changed = {f["path"]: (f.get("additions") or 0) + (f.get("deletions") or 0) for f in files}
    lines = sum(changed.get(p, 0) for p in remaining)
    examined = [*remaining, *(e["path"] for e in security_only)]
    high_risk = [{"path": p, "rule": rule} for p in examined if (rule := high_risk_rule(p, defaults))]
    return {
        "eligible": bool(remaining) and lines < defaults["line_limit"] and not high_risk,
        "lines": lines,
        "line_limit": defaults["line_limit"],
        "high_risk": high_risk,
    }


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


def recorded_head(bodies):
    # A summary of this skill with no marker comes from a version of the skill
    # that did not record the head commit.
    summary = False
    for body in reversed(bodies):
        found = HEAD_MARKER.findall(body or "")
        if found:
            return found[-1], True
        summary = summary or SUMMARY_MARKER in (body or "")
    return None, summary


def review_scope(owner, repo, head_sha, bodies, full):
    base, summary = recorded_head(bodies)
    scope = {"mode": "full", "reason": None, "base_sha": base, "head_sha": head_sha, "paths": None, "error": None}
    if full:
        return {**scope, "reason": "requested"}, None
    if base is None:
        return {**scope, "reason": "no_recorded_head" if summary else "first_review"}, None
    if head_sha.startswith(base):
        return {**scope, "mode": "unchanged", "reason": "no_new_commits"}, None
    compare = f"repos/{owner}/{repo}/compare/{base}...{head_sha}"
    try:
        status = gh(["api", compare, "--jq", ".status"]).strip()
    except Stop as stop:
        # GitHub answers 404 for a commit that a force push left unreachable.
        if "(HTTP 404)" in str(stop):
            return {**scope, "reason": "not_in_history"}, None
        return {**scope, "reason": "compare_failed", "error": str(stop)}, None
    if status != "ahead":
        return {**scope, "reason": "not_in_history"}, None
    try:
        new_diff = gh(["api", compare, "-H", "Accept: application/vnd.github.diff"])
    except Stop as stop:
        return {**scope, "reason": "compare_failed", "error": str(stop)}, None
    return {**scope, "mode": "incremental", "reason": "new_commits"}, new_diff


def scoped_triage(remaining, security_only, body, closing, defaults, scope):
    # Contract judges the whole request against its issue, so it keeps the
    # triage of every path; the other facets follow the new commits.
    whole = triage(remaining, security_only, body, closing, defaults)
    if scope["mode"] != "incremental":
        return whole
    paths = set(scope["paths"])
    new = triage(
        [p for p in remaining if p in paths],
        [e for e in security_only if e["path"] in paths],
        body, closing, defaults,
    )
    reasons = {k: v for k, v in whole["reasons"].items() if k == "Contract"}
    reasons.update((k, v) for k, v in new["reasons"].items() if k != "Contract")
    return {"selected": list(reasons), "reasons": reasons}


def prepare(owner, repo, number, defaults, full=False):
    meta = gh_json([
        "pr", "view", str(number), "--repo", f"{owner}/{repo}", "--json",
        "number,headRefName,headRefOid,baseRefName,title,body,closingIssuesReferences,files",
    ])
    head_sha = meta["headRefOid"]
    threads = gh_json([
        "api", "graphql", "-f", f"query={THREADS_QUERY}",
        "-f", f"owner={owner}", "-f", f"repo={repo}", "-F", f"number={number}",
    ])
    pull = threads["data"]["repository"]["pullRequest"]
    nodes = pull["reviewThreads"]["nodes"]
    bodies = [c.get("body") for c in (pull.get("comments") or {}).get("nodes") or []]
    review_md = read_root_file(owner, repo, head_sha, "REVIEW.md")
    rules = skip_rules(review_md) if review_md is not None else []
    defaults, unknown = apply_overrides(defaults, review_md)
    paths = [f["path"] for f in meta.get("files") or []]
    after_rules, skipped = apply_skips(paths, rules)
    remaining, security_only, default_skipped = apply_default_skips(after_rules, defaults)
    closing = [i["number"] for i in meta.get("closingIssuesReferences") or []]
    sets = thread_sets(nodes)
    scope, new_diff = review_scope(owner, repo, head_sha, bodies, full)
    ci = ci_coverage(review_md, *read_checks(owner, repo, number), checklist_items())
    if scope["mode"] == "unchanged":
        evidence = {"error": f"not written: nothing changed since {scope['base_sha']}"}
    else:
        thread_paths = [p for p in dict.fromkeys(t["path"] for t in sets["open_skill"]) if p in remaining]
        evidence = bundle(owner, repo, number, head_sha, paths, remaining, security_only, review_md, scope, new_diff, thread_paths)
        if scope["mode"] == "incremental":
            if evidence.get("error"):
                scope = {**scope, "mode": "full", "reason": "no_bundle", "error": evidence["error"]}
            else:
                scope = {**scope, "paths": evidence["paths"]}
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
        "threads": sets,
        "scope": scope,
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
        "triage": scoped_triage(remaining, security_only, meta.get("body"), closing, defaults, scope),
        "one_pass": one_pass(meta.get("files") or [], remaining, security_only, defaults),
        "ci": ci,
        "bundle": evidence,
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


def scoped_sections(full_sections, new_diff, paths, thread_paths):
    # A section of the new commits whose header names no path of the request
    # comes from a merge of the base branch, so it stays out.
    order = {p: i for i, p in enumerate(paths)}
    whole = {p: s for p, s in full_sections if p is not None}
    found = [(p, s) for p, s in diff_sections(new_diff, paths) if p is not None and p not in thread_paths]
    found += [(p, whole[p]) for p in thread_paths if p in whole]
    return sorted(found, key=lambda item: order[item[0]])


def write_bundle(owner, repo, number, head_sha, paths, remaining, security_only, review_md, bundle_dir, scope, new_diff, thread_paths):
    incremental = scope["mode"] == "incremental"
    index = {
        "index": os.path.join(bundle_dir, "index.json"),
        "head_sha": head_sha,
        "base_sha": scope["base_sha"] if incremental else None,
        "error": None,
        "diff": os.path.join(bundle_dir, "diff.patch"),
        "full_diff": os.path.join(bundle_dir, "full-diff.patch" if incremental else "diff.patch"),
        "lockfile_diff": None,
        "paths": None,
        "files": {},
        "absent": [],
        "not_held": [],
    }
    full_sections = diff_sections(gh(["pr", "diff", str(number), "--repo", f"{owner}/{repo}"]), paths)
    sections = scoped_sections(full_sections, new_diff, paths, thread_paths) if incremental else full_sections
    reviewed = set(remaining)
    lockfiles = {entry["path"] for entry in security_only}
    with open(index["diff"], "w", encoding="utf-8") as f:
        f.write("".join(s for p, s in sections if p is None or p in reviewed))
    if incremental:
        index["paths"] = [p for p, _ in sections]
        with open(index["full_diff"], "w", encoding="utf-8") as f:
            f.write("".join(s for p, s in full_sections if p is None or p in reviewed))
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


def bundle(owner, repo, number, head_sha, paths, remaining, security_only, review_md, scope, new_diff, thread_paths):
    # A facet fetches its own evidence when the bundle has an error, so a
    # failure here costs tokens, not the review.
    bundle_dir = tempfile.mkdtemp(prefix="review-bundle-")
    try:
        return write_bundle(
            owner, repo, number, head_sha, paths, remaining, security_only, review_md,
            bundle_dir, scope, new_diff, thread_paths,
        )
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
    prep.add_argument("--full", action="store_true", help="examine the full diff, whatever an earlier summary records")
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
            result = prepare(owner, repo, args.number, defaults, args.full)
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
