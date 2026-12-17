#!/usr/bin/env python3
"""
review-prepass.py - the fixed-rule steps of a dx-code-review run on GitHub.

`prepare` fetches the request metadata and the review threads, applies the
skip rules of `REVIEW.md` at the head commit, runs the path triage of the
facets, and writes the result as one JSON file. It also prints that JSON.

`cap-nits` reads the candidates the facets returned, as a JSON array on
stdin, and applies the nit cap and the re-review hold. It prints which nits
are kept and which are held back, in rank order, so that a backfill takes the
next held-back nit.

Both commands read the test-file, Markdown, test-plan, and nit-cap rules from
`procedures/review-defaults.md`, or from the file that --defaults names.

Usage:
  python3 scripts/review-prepass.py prepare --repo <owner>/<repo> --number <n> [--out <file>]
  python3 scripts/review-prepass.py cap-nits --prepass <file>

Exit codes:
  0  printed the result
  2  a `gh` call failed, `REVIEW.md` at the head commit is not a file, or the
     defaults file is missing or incomplete. The error names the command and
     its output, or the file. The review stops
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
# "Closes #12" fills closingIssuesReferences. "Part of #12" or an issue URL
# links an issue too, and the Contract facet then has a contract to read.
ISSUE_REF = re.compile(r"(?:^|[\s(])#\d+\b|/issues/\d+\b")
CITATION = re.compile(r"\S+:\d+")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
BACKTICKED = re.compile(r"`([^`]+)`")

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
    """A failure that stops the review, with the message to print."""


def gh(args):
    """Run `gh` and return its stdout. A non-zero exit raises Stop with the
    command and its output, so the review never runs on partial data."""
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


def read_review_md(owner, repo, head_sha):
    """The text of the root REVIEW.md at the head commit, or None where the
    path does not exist there. A directory or any other error stops."""
    args = ["api", f"repos/{owner}/{repo}/contents/REVIEW.md?ref={head_sha}"]
    command = ["gh", *args]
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
        raise Stop(f"REVIEW.md at {head_sha} is not a file: {' '.join(command)}")
    return base64.b64decode(data.get("content", "")).decode("utf-8")


def sections(text):
    """The (heading, level, items) of each section, where items holds the
    backticked values of each list item, one list per item. A heading or a
    list item inside a code fence does not count."""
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
            if values:
                found[-1][2].append((line, values))
    return found


def skip_rules(text):
    """The backticked globs on the list items under each heading whose text
    contains "skip", at any level. A section runs to the next heading of the
    same or a higher level, so its subsections belong to it."""
    rules, depth = [], None
    for heading, level, items in sections(text):
        if depth is not None and level <= depth:
            depth = None
        if depth is None and "skip" in heading.lower():
            depth = level
        if depth is not None:
            rules.extend(v for _, values in items for v in values)
    return rules


def load_defaults(path):
    """The rules of the defaults file. A missing section stops the review
    rather than running triage with no rule."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as error:
        raise Stop(f"cannot read the review defaults: {error}")
    by_name = {heading.strip().lower(): items for heading, _, items in sections(text)}

    def values(name):
        items = by_name.get(name)
        if not items:
            raise Stop(f"the review defaults in {path} have no values under `## {name}`")
        return items

    test_dirs, test_names = [], []
    for line, found in values("test files"):
        (test_dirs if "director" in line.lower() else test_names).extend(found)
    cap = values("nit cap")[0][1][0]
    if not cap.isdigit():
        raise Stop(f"the nit cap in {path} is not a number: {cap}")
    return {
        "test_dirs": set(test_dirs),
        "test_names": test_names,
        "markdown": [v for _, found in values("markdown files") for v in found],
        "test_plan": [v.lower() for _, found in values("test plan headings") for v in found],
        "nit_cap": int(cap),
    }


def glob_regex(pattern):
    """A glob as a regex over a repository path. `**` crosses directories and
    `*` and `?` do not. A pattern with no `/` matches a name in any directory,
    and a trailing `/` matches everything under that directory."""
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


def name_matches(path, globs):
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(name, g) for g in globs)


def is_test_file(path, defaults):
    dirs = path.split("/")[:-1]
    return any(d in defaults["test_dirs"] for d in dirs) or name_matches(path, defaults["test_names"])


def has_test_plan(body, defaults):
    for line in (body or "").splitlines():
        lead = re.match(r"^\s*(?:#{1,6}\s+|\*\*)\s*(.*)", line)
        if lead and any(lead.group(1).lower().startswith(n) for n in defaults["test_plan"]):
            return True
    return False


def triage(remaining, body, closing, defaults):
    """The facets that the path rules of Choosing the facets select, each with
    the condition that held."""
    reasons = {}
    contract = []
    if closing or ISSUE_REF.search(body or ""):
        contract.append("the request links an issue")
    if has_test_plan(body, defaults):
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
    review_md = read_review_md(owner, repo, head_sha)
    rules = skip_rules(review_md) if review_md is not None else []
    paths = [f["path"] for f in meta.get("files") or []]
    remaining, skipped = apply_skips(paths, rules)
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
        "review_md": {"present": review_md is not None, "skip_rules": rules},
        "paths": {"all": paths, "remaining": remaining, "skipped": skipped},
        "every_path_skipped": bool(paths) and not remaining,
        "triage": triage(remaining, meta.get("body"), closing, defaults),
    }


def is_nit(candidate):
    return "nit" in str(candidate.get("severity", "")).lower()


def cites(candidate):
    return bool(CITATION.search(str(candidate.get("evidence") or "")))


def cap_nits(candidates, prepass, nit_cap):
    """Rank the nits: one whose evidence cites a `file:line` first, then diff
    order. Keep the first nit_cap, or none on a re-review. A missing-test
    candidate is not capped."""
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
