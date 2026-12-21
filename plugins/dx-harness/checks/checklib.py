"""
Shared scaffolding for the harness/checks/*.py scripts: comment stripping,
the source-file walker, the ERROR line format, and the self-test tail.

`checks/` is not a Python package (no `__init__.py`, filenames use hyphens),
so scripts import this module by path with the same importlib snippet
`waiver-reconcile.py` already uses for `audit-record.py`:

    import importlib.util, os
    _CHECKS_DIR = os.path.dirname(os.path.abspath(__file__))
    def _load_checklib():
        path = os.path.join(_CHECKS_DIR, "checklib.py")
        spec = importlib.util.spec_from_file_location("_dx_checklib", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    checklib = _load_checklib()

Rule logic stays in each script; this module holds only the scaffolding that
was duplicated across them.

astgrep_scan() is the one door every check uses to reach ast-grep. It is here
and not in a new checks/*.py file because design-catalog-validate.py's live_checks_count()
counts every checks/*.py except design-catalog-validate.py and checklib.py, and a new file
would be counted as a check script.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

_CHECKS_DIR = os.path.dirname(os.path.abspath(__file__))

# The 8 extensions the general lint-style checks scan.
TARGET_EXTENSIONS = {".css", ".html", ".jsx", ".tsx", ".js", ".ts", ".vue", ".svelte"}

# The one rule -> control-id mapping file for the rendered accessibility layer.
# rendered-check.py resolves each axe finding's control id through it, and reads
# its own `layers` row to name the controls going to manual verification when it
# cannot run.
RULE_MAP_FILENAME = "a11y-rule-map.json"

# Unified, stricter skip policy (component-manifest.py's set). Most scripts
# previously skipped only dotdirs and would have descended into node_modules
# if pointed at a repo root; iter_target_files() now skips both everywhere.
SKIP_DIRS = {"node_modules", ".git", ".next", "dist", "out"}


def strip_block_comments(line, in_comment):
    """
    Return a version of `line` with /* ... */ block-comment spans replaced by
    nothing. `in_comment` is True if the previous line ended inside a block
    comment.
    """
    result = []
    i = 0
    n = len(line)
    while i < n:
        if in_comment:
            end = line.find("*/", i)
            if end == -1:
                break
            else:
                i = end + 2
                in_comment = False
        else:
            start = line.find("/*", i)
            if start == -1:
                result.append(line[i:])
                break
            else:
                result.append(line[i:start])
                i = start + 2
                in_comment = True
    return "".join(result)


def ends_in_block_comment(line, in_comment):
    """Return True if `line` ends inside a /* ... */ block comment."""
    i = 0
    n = len(line)
    while i < n:
        if in_comment:
            end = line.find("*/", i)
            if end == -1:
                return True
            i = end + 2
            in_comment = False
        else:
            start = line.find("/*", i)
            if start == -1:
                return False
            i = start + 2
            in_comment = True
    return in_comment


def iter_target_files(paths, extensions=TARGET_EXTENSIONS, skip_dirs=SKIP_DIRS):
    """
    Walk `paths` (files or directories) and yield ("file", path) for every
    file matching `extensions`, or ("missing", path) for a path that is
    neither a file nor a directory. Skips dotdirs and `skip_dirs` (not just
    dotdirs, the previous per-script policy) when descending directories.
    """
    for p in paths:
        if os.path.isfile(p):
            if os.path.splitext(p)[1].lower() in extensions:
                yield ("file", p)
        elif os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = [
                    d for d in dirs if not d.startswith(".") and d not in skip_dirs
                ]
                for fname in sorted(files):
                    if os.path.splitext(fname)[1].lower() in extensions:
                        yield ("file", os.path.join(root, fname))
        else:
            yield ("missing", p)


# ── ast-grep front end ────────────────────────────────────────────────────────
#
# Every harness check that matches source structure goes through astgrep_scan().
# No check shells out to `ast-grep` itself: the version floor, the config path,
# the explicit file list, the JSON shape and the 0-based to 1-based line
# conversion are enforced once, here. A second copy of any of that is where the
# floor silently stops being enforced.

ASTGREP_MIN_VERSION = (0, 44, 1)
ASTGREP_MIN_VERSION_STR = "0.44.1"

# The harness's own ast-grep project config. It travels with the harness and is
# reached with `-c`, so nothing is written into the repo being checked.
SGCONFIG_PATH = os.path.join(_CHECKS_DIR, "sgconfig.yml")

# Extension to ast-grep language bucket. Four buckets, because an ast-grep rule
# is per language, not per control.
#   - .vue and .svelte are not ast-grep languages at 0.44.1; sgconfig.yml's
#     languageGlobs map them to html so their attributes are reachable.
#   - .js and .jsx alias to tsx safely. .ts does NOT: measured at 0.44.1, a .ts
#     file holding an old-style `<Foo>bar` type assertion returns zero findings
#     at exit 0 under a tsx rule and one finding under a `language: ts` rule.
#     The tsx parse fails and the file's matches vanish with no error.
ASTGREP_LANGUAGE_BY_EXT = {
    ".css": "css",
    ".html": "html",
    ".vue": "html",
    ".svelte": "html",
    ".tsx": "tsx",
    ".jsx": "tsx",
    ".js": "tsx",
    ".ts": "ts",
}

# The root node of each bucket's grammar. A non-empty file that yields no root
# node was not parsed, and a zero-findings result for it cannot be trusted.
ASTGREP_ROOT_KIND = {
    "css": "stylesheet",
    "html": "document",
    "tsx": "program",
    "ts": "program",
}

# How many files to hand one ast-grep invocation. Keeps the argv well inside
# every platform's limit without making the walk itself chatty.
_ASTGREP_BATCH = 100

_astgrep_binary_cache = {}


class AstGrepError(Exception):
    """
    A provisioning or tool failure, not a finding. `str()` is the finished ERROR
    line to print; `stderr` is ast-grep's own stderr, forwarded unchanged.

    Never swallow one of these into a zero-findings result: ast-grep can lose an
    entire file's matches at exit 0, so silence is the failure mode being
    designed against. Print the line, exit 1, print no findings.
    """

    def __init__(self, line, stderr=""):
        super().__init__(line)
        self.line = line
        self.stderr = stderr

    def report(self, out=None, err=None):
        """Print the ERROR line on stdout and ast-grep's stderr on stderr."""
        print(self.line, file=out or sys.stdout)
        if self.stderr:
            print(self.stderr.rstrip("\n"), file=err or sys.stderr)


def parse_astgrep_version(text):
    """
    Read a version tuple out of `ast-grep --version` output ("ast-grep 0.44.1").
    Returns None when no `<major>.<minor>.<patch>` can be found.
    """
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def astgrep_version_ok(found, floor=ASTGREP_MIN_VERSION):
    """True when `found` (a version tuple) is at or above `floor`."""
    return found is not None and found >= floor


def astgrep_language_for(path):
    """The ast-grep language bucket for a path, or None when it has no bucket."""
    return ASTGREP_LANGUAGE_BY_EXT.get(os.path.splitext(path)[1].lower())


def _resolve_astgrep(check_name):
    """Return the ast-grep binary path, or raise AstGrepError."""
    if "binary" in _astgrep_binary_cache:
        return _astgrep_binary_cache["binary"]
    binary = shutil.which("ast-grep") or shutil.which("sg")
    if binary is None:
        raise AstGrepError(
            f"ERROR {check_name}: cannot run ast-grep, install ast-grep >= "
            f"{ASTGREP_MIN_VERSION_STR} "
            f"(brew install ast-grep, or npm i -g @ast-grep/cli)"
        )
    try:
        proc = subprocess.run(
            [binary, "--version"], capture_output=True, text=True, check=False
        )
    except OSError:
        raise AstGrepError(
            f"ERROR {check_name}: cannot run ast-grep, install ast-grep >= "
            f"{ASTGREP_MIN_VERSION_STR} "
            f"(brew install ast-grep, or npm i -g @ast-grep/cli)"
        )
    raw = (proc.stdout or proc.stderr or "").strip()
    found = parse_astgrep_version(raw)
    if found is None:
        raise AstGrepError(
            f"ERROR {check_name}: cannot read ast-grep version from '{raw}', "
            f"require >= {ASTGREP_MIN_VERSION_STR}"
        )
    if not astgrep_version_ok(found):
        shown = ".".join(str(n) for n in found)
        raise AstGrepError(
            f"ERROR {check_name}: ast-grep {shown} is below the required "
            f"{ASTGREP_MIN_VERSION_STR}, upgrade ast-grep"
        )
    _astgrep_binary_cache["binary"] = binary
    return binary


def _astgrep_rule_filter(check_name):
    """Rule ids this check runs: its own, plus the shared structural rules."""
    return f"^(shared|{re.escape(check_name)})-"


def _run_astgrep(binary, check_name, files):
    """One `ast-grep scan` invocation over an explicit file list. Returns the
    parsed JSON list, or raises AstGrepError."""
    cmd = [
        binary, "scan",
        "-c", SGCONFIG_PATH,
        "--filter", _astgrep_rule_filter(check_name),
        "--include-metadata",
        "--json=compact",
    ] + list(files)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise AstGrepError(f"ERROR {check_name}: cannot run ast-grep, {exc}")
    stderr = proc.stderr or ""
    if proc.returncode not in (0, 1):
        bad_rule = re.search(r"Cannot parse rule (\S+)", stderr)
        if bad_rule:
            raise AstGrepError(
                f"ERROR {check_name}: rule {bad_rule.group(1)} is not a valid "
                f"ast-grep rule, see stderr",
                stderr,
            )
        raise AstGrepError(
            f"ERROR {check_name}: ast-grep exited {proc.returncode}, see stderr",
            stderr,
        )
    try:
        return json.loads(proc.stdout or "[]")
    except ValueError:
        raise AstGrepError(
            f"ERROR {check_name}: cannot parse ast-grep JSON output", stderr
        )


def _candidate_from_match(match, host_file=None, embedded=False):
    """Normalise one ast-grep JSON match into a candidate record."""
    meta = match.get("metadata") or {}
    start = match["range"]["start"]
    end = match["range"]["end"]
    return {
        "control": meta.get("control"),
        "check": meta.get("check"),
        "surface": meta.get("surface"),
        "context": meta.get("context"),
        "rule_id": match.get("ruleId"),
        "file": host_file or match["file"],
        # ast-grep's JSON line and column are 0-based; emit_error is 1-based.
        # This is the only place the conversion happens.
        "line": start["line"] + 1,
        "column": start["column"] + 1,
        "end_line": end["line"] + 1,
        "end_column": end["column"] + 1,
        "text": match.get("text", ""),
        "node_kind": meta.get("kind"),
        "language": match.get("language"),
        "metadata": meta,
        "embedded": embedded,
    }


def _blanked_prefix(source, line, column):
    """
    The part of `source` before (1-based) `line`/`column`, with every character
    except the newlines replaced by a space. Prefixing an extracted region with
    this makes the region's line and column numbers in a standalone file equal
    its line and column numbers in the host file.
    """
    lines = source.splitlines(keepends=True)
    out = []
    for raw in lines[: line - 1]:
        out.append(re.sub(r"[^\n]", " ", raw))
    if line - 1 < len(lines):
        out.append(re.sub(r"[^\n]", " ", lines[line - 1][: column - 1]))
    return "".join(out)


def _terminated(text):
    """
    Close an embedded region's last declaration if the author left it open.

    Measured at 0.44.1: tree-sitter-css yields no declaration node for a
    declaration list with no trailing semicolon, so `style="padding: 15px"` and
    styled.div`color: red` would each lose their only candidate. The semicolon is
    appended past the end of the region, so no line or column before it moves.
    """
    stripped = text.rstrip()
    if stripped and not stripped.endswith((";", "}", "{")):
        return text + ";"
    return text


def _mask_template_interpolations(text):
    """Replace `${...}` spans with same-width CSS-safe text.

    A tagged template is valid JavaScript even when its interpolation makes the
    extracted fragment invalid CSS. Masking the interpolation lets tree-sitter
    keep parsing declarations after it without moving their host coordinates.
    Newlines are preserved and the first non-newline character becomes `0`, a
    valid CSS value token; every other character becomes a space.
    """
    chars = list(text)
    i = 0
    while i < len(chars) - 1:
        if chars[i] != "$" or chars[i + 1] != "{":
            i += 1
            continue
        start = i
        depth = 1
        quote = None
        escaped = False
        i += 2
        while i < len(chars) and depth:
            char = chars[i]
            if quote is not None:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
            elif char in ("'", '"', "`"):
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            i += 1
        if depth:
            break
        wrote_value = False
        for j in range(start, i):
            if chars[j] in ("\n", "\r"):
                continue
            chars[j] = "0" if not wrote_value else " "
            wrote_value = True
    return "".join(chars)


def _position_after(line, column, text):
    """Advance a 1-based source position across `text`."""
    for char in text:
        if char == "\n":
            line, column = line + 1, 1
        else:
            column += 1
    return line, column


def _template_body_region(region):
    """Narrow a tagged-template candidate to the text between its backticks."""
    if region["metadata"].get("kind") != "template_string":
        return region
    text = region["text"]
    first, last = text.find("`"), text.rfind("`")
    if first < 0 or last <= first:
        return region
    prefix = text[:first + 1]
    body = text[first + 1:last]
    start_line, start_column = _position_after(
        region["line"], region["column"], prefix
    )
    end_line, end_column = _position_after(start_line, start_column, body)
    narrowed = dict(region)
    narrowed.update({
        "line": start_line,
        "column": start_column,
        "end_line": end_line,
        "end_column": end_column,
        "text": body,
    })
    return narrowed


def _scan_embedded_css(binary, check_name, regions):
    """
    Re-scan embedded CSS regions (a <style> block or a style="…" attribute in
    html/vue/svelte, a tagged style template literal in js/ts/jsx/tsx) with the
    css rules, so a style context is matched by CSS rules wherever it is written.

    Each region is written to a temp .css file behind a blanked prefix, so every
    line and column the css rules report is already the host file's own.
    """
    if not regions:
        return []
    sources = {}
    out = []
    with tempfile.TemporaryDirectory(prefix="dx-astgrep-") as tmp:
        region_by_temp = {}
        for i, raw_region in enumerate(regions):
            region = _template_body_region(raw_region)
            host = region["file"]
            if host not in sources:
                try:
                    with open(host, encoding="utf-8", errors="replace") as fh:
                        sources[host] = fh.read()
                except OSError:
                    sources[host] = None
            source = sources[host]
            if source is None:
                continue
            prefix = _blanked_prefix(source, region["line"], region["column"])
            temp_path = os.path.join(tmp, f"region-{i}.css")
            with open(temp_path, "w", encoding="utf-8") as fh:
                css = _mask_template_interpolations(region["text"])
                fh.write(prefix + _terminated(css))
            region_by_temp[os.path.realpath(temp_path)] = region
        if not region_by_temp:
            return []
        temp_files = sorted(region_by_temp)
        for i in range(0, len(temp_files), _ASTGREP_BATCH):
            batch = temp_files[i:i + _ASTGREP_BATCH]
            for match in _run_astgrep(binary, check_name, batch):
                region = region_by_temp.get(os.path.realpath(match["file"]))
                if region is None:
                    continue
                cand = _candidate_from_match(match, host_file=region["file"], embedded=True)
                if cand["surface"] in ("parsed", "style-region"):
                    continue
                out.append(_clamp_to_region(cand, region))
    return out


def _clamp_to_region(cand, region):
    """
    Pull a candidate's end back inside its region. Only _terminated()'s appended
    semicolon can push it past, and that character is not in the host file, so a
    candidate must never claim it.
    """
    end = (cand["end_line"], cand["end_column"])
    limit = (region["end_line"], region["end_column"])
    if end > limit:
        cand["end_line"], cand["end_column"] = limit
        if cand["text"].endswith(";"):
            cand["text"] = cand["text"][:-1]
    return cand


def astgrep_scan(paths, check_name):
    """
    The single entry point every harness check uses to reach ast-grep.

    `paths` is an explicit list of FILES, because the caller walks the tree with
    iter_target_files(), because `ast-grep scan` applies .gitignore semantics
    when it walks a directory itself and iter_target_files() does not. Files
    whose extension has no ast-grep language bucket are ignored.

    `check_name` is the check's own name ("token-audit"). It selects the rules
    (`^(shared|<check_name>)-`) and prefixes every ERROR line raised.

    Returns a list of candidate records, sorted by (file, line, column, rule id).
    Each record is a plain dict:

        control    str or None   rule metadata.control, e.g. "TOK-1". None on a
                                 structural rule that carries no control id
        check      str           rule metadata.check
        surface    str           rule metadata.surface, what the candidate is
                                 for ("style", "text", "code", "comment",
                                 "style-region", "parsed", …)
        context    str or None   rule metadata.context, e.g. "className"
        rule_id    str           the ast-grep rule id that matched
        file       str           the path as handed in (the HOST path, even for
                                 a candidate found inside an embedded region)
        line       int           1-based, matching emit_error
        column     int           1-based
        end_line   int           1-based
        end_column int           1-based
        text       str           the matched node's text, what policy parses
        node_kind  str or None   rule metadata.kind
        language   str           the ast-grep language that matched
        metadata   dict          the rule's whole metadata block
        embedded   bool          True when found by re-scanning an embedded
                                 CSS region rather than the host file itself

    Raises AstGrepError for every tool and provisioning failure, including a
    non-empty file that produced no syntax tree. A caller prints the error and
    exits 1; it never treats the failure as a clean run.
    """
    files = []
    for p in paths:
        if astgrep_language_for(p) is not None:
            files.append(p)
    if not files:
        # `ast-grep scan` with no PATHS scans ".", so never let that happen.
        return []
    if not os.path.isfile(SGCONFIG_PATH):
        raise AstGrepError(
            f"ERROR {check_name}: cannot read ast-grep config {SGCONFIG_PATH}"
        )
    binary = _resolve_astgrep(check_name)

    candidates = []
    parsed_files = set()
    regions = []
    ordered = sorted(dict.fromkeys(files))
    for i in range(0, len(ordered), _ASTGREP_BATCH):
        batch = ordered[i:i + _ASTGREP_BATCH]
        for match in _run_astgrep(binary, check_name, batch):
            cand = _candidate_from_match(match)
            if cand["surface"] == "parsed":
                parsed_files.add(os.path.realpath(cand["file"]))
                continue
            if cand["surface"] == "style-region":
                # A region ast-grep already parsed as CSS needs no re-scan: that
                # covers a .css file and, measured at 0.44.1, a <style> block
                # inside html/vue/svelte, which ast-grep parses as CSS in place.
                # A style="…" attribute and a tagged style template literal are
                # not parsed as CSS, so those two are re-scanned.
                if (cand["language"] or "").lower() != "css":
                    regions.append(cand)
            candidates.append(cand)

    for path in ordered:
        try:
            empty = os.path.getsize(path) == 0
        except OSError:
            empty = False
        if empty or os.path.realpath(path) in parsed_files:
            continue
        lang = astgrep_language_for(path)
        raise AstGrepError(
            f"ERROR {check_name}: ast-grep parsed no {lang} syntax tree for "
            f"{path}, a zero-findings result cannot be trusted"
        )

    candidates.extend(_scan_embedded_css(binary, check_name, regions))
    candidates.sort(key=lambda c: (c["file"], c["line"], c["column"], c["rule_id"] or ""))
    return candidates


def surface_lines(source_lines, candidates, surfaces):
    """
    Rebuild each source line as only the text ast-grep offered as a candidate on
    the wanted `surfaces`, with every other character blanked to a space and
    every comment span removed. Returns a dict of 1-based line number to text.

    This is the seam: ast-grep decides which spans of a file are code, and which
    of those are a style context; the policy layer then reads the values out of
    those spans exactly as it always has. A parser never offers comment text as
    code, so the comment-stripping machinery is gone rather than moved.
    """
    wanted = set(surfaces)
    spans = {}
    comments = {}
    for cand in candidates:
        bucket = comments if cand["surface"] == "comment" else (
            spans if cand["surface"] in wanted else None
        )
        if bucket is None:
            continue
        for lineno, start, end in _candidate_line_spans(cand, source_lines):
            bucket.setdefault(lineno, []).append((start, end))

    out = {}
    for lineno, keep in spans.items():
        raw = source_lines[lineno - 1] if lineno - 1 < len(source_lines) else ""
        chars = [" "] * len(raw)
        for start, end in keep:
            for i in range(max(0, start), min(len(raw), end)):
                chars[i] = raw[i]
        for start, end in comments.get(lineno, ()):
            for i in range(max(0, start), min(len(raw), end)):
                chars[i] = " "
        out[lineno] = "".join(chars)
    return out


def _candidate_line_spans(cand, source_lines):
    """Yield (1-based line, start col, end col) 0-based-column spans a candidate
    covers. A multi-line node covers each of its lines."""
    first, last = cand["line"], cand["end_line"]
    for lineno in range(first, last + 1):
        if lineno - 1 >= len(source_lines):
            break
        width = len(source_lines[lineno - 1])
        start = cand["column"] - 1 if lineno == first else 0
        end = cand["end_column"] - 1 if lineno == last else width
        yield (lineno, start, end)


# ── Parity corpus ─────────────────────────────────────────────────────────────
#
# fixtures/parity/ holds the known-positive and known-negative corpus, plus one
# expected/<fixture>.<check>.txt record per fixture and check. Every record was
# produced by the PRE-swap engine and committed before the swap, so a diff to
# expected/ in review means either a fixture changed or the swap changed a
# decision, and the second is forbidden. See fixtures/parity/README.md.

PARITY_DIR = os.path.join(_CHECKS_DIR, "fixtures", "parity")
PARITY_GROUPS = ("known-positive", "known-negative")


def parity_fixtures():
    """(group, basename, path) for every parity-corpus fixture, in a stable order.
    A missing group directory raises, so a renamed folder cannot empty the
    corpus and let every parity case pass."""
    out = []
    for group in PARITY_GROUPS:
        d = os.path.join(PARITY_DIR, group)
        for name in sorted(os.listdir(d)):
            if name.startswith("."):
                continue
            out.append((group, name, os.path.join(d, name)))
    return out


def parity_expected(name, check_name):
    """The recorded pre-swap output lines for one fixture and check."""
    path = os.path.join(PARITY_DIR, "expected", f"{name}.{check_name}.txt")
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().splitlines()
    except OSError:
        return None


def parity_normalise(lines, path, name):
    """
    Rewrite emitted lines into the path-independent form the records hold: the
    fixture's basename in place of whatever relative path the caller's working
    directory produced.
    """
    rel = os.path.relpath(path)
    return [ln.replace(rel, name) for ln in lines]


_PARITY_KEY_RE = re.compile(r"^\S+ (\S+?):(\d+)(?::\d+)? ((?:\[[^\]]+\])+)")


def parity_key(line):
    """The part of a finding line that a parity record pins: `file:line [ID]`,
    with a `[waiver-claimed]` tag where the line has one. The message and its
    `suggest:` text are left out, so a reworded suggestion is not a changed
    decision. A line of another shape is its own key, so it is never dropped."""
    m = _PARITY_KEY_RE.match(line)
    return f"{m.group(1)}:{m.group(2)} {m.group(3)}" if m else line


def parity_cases(check_name, scan_one):
    """
    Compare every corpus fixture against its recorded pre-swap output, by the
    file, line, and control ID of each finding. Returns (failures, case_count)
    for the caller's --self-test to fold in.

    `scan_one(path)` runs the check over one fixture and returns its emitted
    lines. Both check scripts call this rather than each keeping a copy of the
    comparison, so the corpus is read one way only.
    """
    failures = []
    count = 0
    fixtures = parity_fixtures()
    for group in PARITY_GROUPS:
        if not any(g == group for g, _, _ in fixtures):
            failures.append(f"FAIL parity {group}: no fixture in {os.path.join(PARITY_DIR, group)}")
    for group, name, path in fixtures:
        count += 1
        want = parity_expected(name, check_name)
        got = parity_normalise(scan_one(path), path, name)
        if want is None:
            failures.append(f"FAIL parity {group}/{name}: no expected record")
            continue
        want_keys = [parity_key(ln) for ln in want]
        got_keys = [parity_key(ln) for ln in got]
        missing = [k for k in want_keys if want_keys.count(k) > got_keys.count(k)]
        unexpected = [k for k in got_keys if got_keys.count(k) > want_keys.count(k)]
        if missing or unexpected:
            failures.append(f"FAIL parity {group}/{name}: missing: {sorted(set(missing))!r}; "
                            f"unexpected: {sorted(set(unexpected))!r}")
        if group == "known-negative" and got:
            failures.append(f"FAIL parity {group}/{name}: want no ERROR; got: {got!r}")
    return failures, count


def group_candidates(candidates):
    """Bucket astgrep_scan()'s records by the file they belong to, so a check can
    walk files while paying for one ast-grep invocation."""
    by_file = {}
    for cand in candidates:
        by_file.setdefault(os.path.realpath(cand["file"]), []).append(cand)
    return by_file


def parse_rules_flag(args, valid_rules):
    """Additive `--rules ID1,ID2` (or `--rules=ID1`). Removes the flag from
    `args` in place; returns the control-id set (or None when absent). Raises
    ValueError on an unknown or empty id so the caller can fail as a usage
    error. The default (no flag) selects every id, unchanged."""
    rules = None
    i = 0
    while i < len(args):
        a = args[i]
        val = None
        if a == "--rules":
            if i + 1 >= len(args):
                raise ValueError("--rules needs a comma-separated control-id list")
            val = args[i + 1]
            del args[i:i + 2]
        elif a.startswith("--rules="):
            val = a[len("--rules="):]
            del args[i]
        else:
            i += 1
            continue
        ids = {r.strip().upper() for r in val.split(",") if r.strip()}
        if not ids:
            raise ValueError("--rules needs at least one control id")
        unknown = ids - valid_rules
        if unknown:
            raise ValueError(
                f"--rules: unknown id(s) {sorted(unknown)}; valid: {sorted(valid_rules)}"
            )
        rules = ids if rules is None else (rules | ids)
    return rules


def emit_error(rel, lineno, ctl, found, suggest, extra=None):
    """The canonical `ERROR {rel}:{lineno} [{ctl}] {found} — suggest: {suggest}`
    line. detect.py's `_FINDING_RE` reverse-parses this exact shape — change
    them together.

    `extra` fills the optional second bracket — `[{ctl}][{extra}]` — which
    `_FINDING_RE` already tolerates and discards. token-audit.py's
    `[waiver-claimed]` uses it.

    `lineno` is a 1-based source line for a static check. A rendered check has
    no source line, so the slot carries a run-matrix cell instead — see
    `emit_rendered_error` — and `_FINDING_RE`'s position group is wide enough
    for both. A digits-only position still parses back to an integer line.
    """
    tail = f"[{extra}]" if extra else ""
    return f"ERROR {rel}:{lineno} [{ctl}]{tail} {found} — suggest: {suggest}"


def emit_rendered_error(route, cell, ctl, found, suggest, extra=None):
    """The rendered check's finding line: `ERROR {route}:{cell} [{ctl}] …`.

    A rendered finding has a URL and a DOM node where a static one has a file
    and a line, so the two-field shape is kept and filled with the rendered
    analogue: `route` is the served path with its leading slash
    (`/standards/slp-4`) and `cell` names the run-matrix cell that produced it
    (`360-light`, `1280-dark`, `1280-reduced-motion`).

    A leading slash is what tells the two apart: `emit_error` is always given a
    repo-relative path, which never starts with one. The route is the path
    only, never the full URL — a scheme's `//` would put a second colon in the
    file half and mis-split the line. The origin belongs in a NOTE.
    """
    if not str(route).startswith("/"):
        route = "/" + str(route).lstrip("/")
    return emit_error(route, cell, ctl, found, suggest, extra=extra)


CATALOG_PATH = os.path.join(os.path.dirname(_CHECKS_DIR), "standards", "catalog.yaml")
# The catalogue before #540 removed the ported and generic controls. Only a
# self-test reads it, for a check that still names a removed control.
SELF_TEST_CATALOG_PATH = os.path.join(_CHECKS_DIR, "fixtures", "catalog", "catalog-before-540.yaml")


def use_self_test_catalog():
    """Point every catalogue read in this process at SELF_TEST_CATALOG_PATH.
    A check's self-test calls it first; a scan never does."""
    global CATALOG_PATH
    CATALOG_PATH = SELF_TEST_CATALOG_PATH

_CATALOG_ID_RE = re.compile(r"^\s*-\s+id:\s*([A-Z][A-Z0-9]*-\d+)\s*$")
# A control's own top-level field: four spaces of indent, then `key: value`.
# Deeper lines (fails_when bullets, refs) never match.
_CATALOG_FIELD_RE = re.compile(r"^    ([a-z_]+):\s*(.*?)\s*$")
_CATALOG_LIST_FIELDS = ("phase", "applies_to", "products", "audiences")
_CATALOG_TEXT_FIELDS = ("tier", "title", "verify", "detail", "enforced", "script")


def _catalog_value(raw):
    """A one-line catalogue value: a `[a, b]` flow list becomes a list, a
    double-quoted string loses its quotes, anything else stays verbatim."""
    if raw.startswith("[") and raw.endswith("]"):
        return [v.strip() for v in raw[1:-1].split(",") if v.strip()]
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        return raw[1:-1]
    return raw


def catalog_controls(path=None):
    """
    Every control in `standards/catalog.yaml`, in catalogue order, as a dict of
    the fields a rule list needs: `id`, `tier`, `title`, `verify`, `detail`
    (the path relative to `standards/`, or absent), `enforced` and `script`
    (absent when the catalogue leaves them out), and the `phase`,
    `applies_to`, `products`, and `audiences` lists (a scope field is absent
    when the control is global). Parsed with stdlib regexes, so it works where
    PyYAML is absent; every one of these fields is written on one line.

    Returns [] when the catalogue cannot be read. A caller that needs the
    rules treats that as a tool failure, never as an empty scope.
    """
    controls = []
    try:
        with open(path or CATALOG_PATH, encoding="utf-8") as fh:
            for line in fh:
                m = _CATALOG_ID_RE.match(line)
                if m:
                    controls.append({"id": m.group(1)})
                    continue
                f = _CATALOG_FIELD_RE.match(line)
                if controls and f and f.group(2) and f.group(1) in (
                        _CATALOG_LIST_FIELDS + _CATALOG_TEXT_FIELDS):
                    controls[-1][f.group(1)] = _catalog_value(f.group(2))
    except OSError:
        return []
    return controls


# ── Base rules ────────────────────────────────────────────────────────────────
#
# The base layer in standards/rules/ (ADR-0001, ADR-0002). A lint rule is a
# file. A judged rule has no file: its row in the MAPPING.md of its category
# holds its title and its tier (ADR-0003 decision 3). redirects.yaml maps each
# old catalogue code to the base rules that replace it.

DEFAULT_AUDIENCE = "teachers"

RULES_DIR = os.path.join(os.path.dirname(_CHECKS_DIR), "standards", "rules")
PRESETS_DIR = os.path.join(os.path.dirname(_CHECKS_DIR), "standards", "presets")
_RULE_DOCS = {"README.md", "MAPPING.md"}
_BASE_CODE_RE = re.compile(r"([A-Z][A-Z0-9]*)-(\d+)([a-z])")
_FRONT_FIELD_RE = re.compile(r"^([A-Za-z_]+):\s*(.*?)\s*$")
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def _frontmatter_fields(text):
    """The one-line `key: value` fields of a `---` frontmatter block, or {}."""
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    fields = {}
    for line in text[4:end if end != -1 else len(text)].splitlines():
        m = _FRONT_FIELD_RE.match(line)
        if m and m.group(2):
            fields[m.group(1)] = _catalog_value(m.group(2))
    return fields


def rule_parameters(path):
    """The `parameters` map of a rule file's frontmatter, or None when the file
    has no frontmatter or PyYAML is not installed. A parameter value can be a
    nested list or map, so this reads the frontmatter with PyYAML, unlike the
    one-line fields that base_rules() reads. Raises OSError when the file
    cannot be read."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not m:
        return None
    try:
        import yaml
    except ImportError:
        return None
    try:
        data = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return None
    params = data.get("parameters") if isinstance(data, dict) else None
    return params if isinstance(params, dict) else None


def _code_key(code):
    m = _BASE_CODE_RE.fullmatch(code)
    return (m.group(1), int(m.group(2)), m.group(3)) if m else (code, 0, "")


def _judged_rows(mapping_path, category):
    """The judged rules in one MAPPING.md: each row whose Check cell is
    `judged`, with the title after the code and the tier from the Tier column."""
    rules = []
    with open(mapping_path, encoding="utf-8") as fh:
        columns = None
        for line in fh:
            if not line.startswith("|"):
                columns = None
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) > 2 and cells[1] == "Rule" and cells[2] == "Check":
                columns = {name: i for i, name in enumerate(cells)}
                continue
            if columns is None or len(cells) <= columns["Check"]:
                continue
            if cells[columns["Check"]] != "judged":
                continue
            rule_cell = cells[columns["Rule"]]
            m = _BASE_CODE_RE.search(rule_cell)
            if not m:
                continue
            tier_at = columns.get("Tier")
            title = _MD_LINK_RE.sub(r"\1", rule_cell[m.end():]).strip(" `")
            rules.append({
                "id": m.group(0), "category": category, "check": "judged",
                "title": title.rstrip("."),
                "tier": cells[tier_at] if tier_at is not None and tier_at < len(cells) else "",
                "detail": mapping_path,
            })
    return rules


def base_rules(rules_dir=None):
    """Every base rule, lint and judged, ordered by category folder and code.

    A lint rule takes its code, tier, and check from its frontmatter, its title
    from its `# <code>: <title>` heading, and its detail path from its file. A
    judged rule comes from its MAPPING.md row (_judged_rows). A retired row and
    an out-of-scope row are not rules. Returns [] when the folder cannot be
    read: a caller that needs the rules treats that as a tool failure.
    """
    rules_dir = rules_dir or RULES_DIR
    rules = []
    try:
        categories = sorted(entry for entry in os.listdir(rules_dir)
                            if not entry.startswith(".")
                            and os.path.isdir(os.path.join(rules_dir, entry)))
        for category in categories:
            folder = os.path.join(rules_dir, category)
            for name in sorted(os.listdir(folder)):
                path = os.path.join(folder, name)
                if not name.endswith(".md"):
                    continue
                if name == "MAPPING.md":
                    rules.extend(_judged_rows(path, category))
                    continue
                if name in _RULE_DOCS:
                    continue
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
                fields = _frontmatter_fields(text)
                code = fields.get("code")
                if not code:
                    continue
                heading = re.search(rf"^# {re.escape(code)}:\s*(.+?)\s*$", text, re.MULTILINE)
                rules.append({
                    "id": code, "category": category, "tier": fields.get("tier", ""),
                    "check": fields.get("check", ""),
                    "title": heading.group(1) if heading else fields.get("slug", ""),
                    "detail": path,
                })
    except OSError:
        return []
    rules.sort(key=lambda rule: (rule["category"], _code_key(rule["id"])))
    return rules


def rule_redirects(path=None):
    """The `codes` map of redirects.yaml: {old catalogue code: [base rule codes]}.
    Parsed with stdlib regexes; each entry is one `  CODE: [a, b]` line.
    Returns {} when the file cannot be read."""
    codes = {}
    section = None
    try:
        with open(path or os.path.join(RULES_DIR, "redirects.yaml"), encoding="utf-8") as fh:
            for line in fh:
                top = re.match(r"^([A-Za-z]+):\s*$", line)
                if top:
                    section = top.group(1)
                    continue
                m = re.match(r"^  ([A-Z][A-Z0-9]*-\d+):\s*(\[.*\])\s*$", line)
                if section == "codes" and m:
                    codes[m.group(1)] = _catalog_value(m.group(2))
    except OSError:
        return {}
    return codes


def base_rule_tiers(rules_dir=None):
    """{base rule code: tier} for every base rule in standards/rules/ that has
    a tier. Raises RulesUnresolvedError when the rules cannot be read, never
    an empty map."""
    rules = base_rules(rules_dir)
    if not rules:
        raise RulesUnresolvedError(rules_dir or RULES_DIR)
    return {rule["id"]: rule["tier"] for rule in rules if rule.get("tier")}


def placeholder_controls(controls, redirects):
    """The catalogue controls that no base rule replaces: the ones that are not
    a key of the `codes` map in redirects.yaml. These are the stack, domain, and
    product controls, and any generic control that has not moved yet."""
    return [c for c in controls if c["id"] not in redirects]


class SelectionError(ValueError):
    """Raised when a product's configuration or its preset cannot be read."""


def _selectors(raw, where):
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(s, str) for s in raw):
        raise SelectionError(f"{where} is not a list of rule codes")
    return raw


def _read_config(path, seen=()):
    """The `select` and `preset` of a design-lint.config.json, with the files it
    `extends` loaded first, as design-lint loads them. `select` is a union, and
    `preset` belongs to the last file that sets it."""
    real = os.path.realpath(path)
    if real in seen:
        raise SelectionError(f"{path} extends itself")
    try:
        with open(path, encoding="utf-8") as fh:
            own = json.load(fh)
    except OSError as exc:
        raise SelectionError(f"cannot read {path}: {exc.strerror}") from exc
    except ValueError as exc:
        raise SelectionError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(own, dict):
        raise SelectionError(f"{path}: the config is not an object")
    select, preset = [], None
    for ref in own.get("extends") or []:
        target = os.path.join(os.path.dirname(path), ref)
        if not os.path.isfile(target):
            raise SelectionError(f"{path}: extends {ref}, which does not exist")
        base = _read_config(target, seen + (real,))
        select += [s for s in base["select"] if s not in select]
        preset = base["preset"] or preset
    select += [s for s in _selectors(own.get("select"), f"{path}: select") if s not in select]
    if own.get("preset") is not None:
        preset = own["preset"]
    return {"select": select, "preset": preset}


def _preset_ignore(name, presets_dir=None):
    """The `ignore` list of a domain preset's frontmatter, as a flow list or a
    block list. Raises SelectionError when no file defines the preset."""
    path = os.path.join(presets_dir or PRESETS_DIR, f"{name}.md")
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise SelectionError(f"the config names preset {name!r}, and no file defines it "
                             f"at {path}") from exc
    end = text.find("\n---", 4) if text.startswith("---\n") else -1
    lines = text[4:end].splitlines() if end != -1 else []
    ignore = []
    for i, line in enumerate(lines):
        m = re.match(r"^ignore:\s*(.*?)\s*$", line)
        if not m:
            continue
        if m.group(1):
            ignore = _catalog_value(m.group(1))
            break
        for item in lines[i + 1:]:
            entry = re.match(r"^\s+-\s+(.+?)\s*$", item)
            if not entry:
                break
            ignore.append(entry.group(1).strip("\"'"))
        break
    return {"name": name, "file": path, "ignore": ignore if isinstance(ignore, list) else []}


def product_selection(repo_root, presets_dir=None):
    """The rule selection of a product, from the keys design-lint reads
    (ADR-0003 decision 4): `select` and `preset` in design-lint.config.json at
    `repo_root`, and `ignore` in that preset. `config` is None when the product
    has no config file. Raises SelectionError when a file cannot be read."""
    path = os.path.join(repo_root, "design-lint.config.json")
    if not os.path.isfile(path):
        return {"config": None, "select": [], "preset": None, "ignore": []}
    config = _read_config(path)
    preset = None
    if config["preset"] is not None:
        if not isinstance(config["preset"], str):
            raise SelectionError(f"{path}: preset is not a name")
        preset = _preset_ignore(config["preset"], presets_dir)
    return {"config": path, "select": config["select"], "preset": preset,
            "ignore": preset["ignore"] if preset else []}


def expand_selectors(selectors, known, redirects):
    """The set of rule codes that `selectors` names. A selector is a rule code,
    an old catalogue code that redirects.yaml maps, or a category prefix such as
    `CNT`, as design-lint reads one. Raises UnknownRuleError with each selector
    that names none of them: a run that guessed past a typo would drop rules."""
    prefixes = {code.rsplit("-", 1)[0] for code in known}
    codes, unknown = set(), set()
    for selector in selectors:
        if selector in known:
            codes.add(selector)
        elif selector in redirects:
            codes.update(redirects[selector])
        elif selector in prefixes:
            codes.update(code for code in known if code.startswith(f"{selector}-"))
        else:
            unknown.add(selector)
    if unknown:
        raise UnknownRuleError(unknown)
    return codes


def resolve_in_scope(rules, controls, redirects, dimension=None, product=None,
                     audience=DEFAULT_AUDIENCE, select=(), ignore=()):
    """The rules on a run's in-scope list (ADR-0003): the base rules, then the
    placeholder controls of catalog.yaml.

    A placeholder control keeps the product and audience scope of
    resolve_rules(). With a `dimension`, only that dimension's DIMENSION_RULES
    stay. A non-empty `select` keeps only the rules it names, and `ignore`
    removes the rules it names. Every L0 rule stays whatever the filters,
    because L0 is never scoped out (ADR-0001 decision 2). Raises
    UnknownRuleError when `select` or `ignore` names a code that no rule,
    placeholder control, or redirect has.
    """
    if dimension is not None and dimension not in DIMENSION_RULES:
        raise ValueError(f"unknown dimension {dimension!r}")
    placeholders = resolve_rules(placeholder_controls(controls, redirects),
                                 product=product, audience=audience)
    candidates = list(rules) + placeholders
    known = {c["id"] for c in rules} | {c["id"] for c in placeholder_controls(controls, redirects)}
    selected = expand_selectors(select, known, redirects) if select else None
    ignored = expand_selectors(ignore, known, redirects)
    in_scope = []
    for c in candidates:
        if c.get("tier") != "L0":
            if dimension is not None and c["id"] not in DIMENSION_RULES[dimension]:
                continue
            if selected is not None and c["id"] not in selected:
                continue
            if c["id"] in ignored:
                continue
        in_scope.append(c)
    return in_scope


# ── In-scope rule list ────────────────────────────────────────────────────────
#
# The rules a design run reads. The list command (scripts/in-scope-rules.py)
# resolves the base rules and the placeholder controls with resolve_in_scope().
# The checks resolve the catalogue with resolve_rules() until #539 moves them.

# The rules each pass dimension selects (ADR-0003 decision 1). A base rule
# that no row lists is outside every pass. A placeholder control keeps its
# catalogue code until it leaves catalog.yaml. The L0 floor is added to every
# dimension by the resolution, not listed here. The self-test fails when a pass
# SKILL.md stops naming a rule here, directly or through redirects.yaml.
DIMENSION_RULES = {
    "copy": ["CNT-2a", "CNT-3a", "CNT-4a", "CNT-5a", "CNT-5b", "CNT-6a", "CNT-6b",
             "CNT-7a", "CNT-8a", "CNT-9a", "CNT-11a", "CNT-12a", "CNT-12b", "CNT-13a",
             "CNT-13b", "CNT-15a", "CNT-15b", "WU-10c", "WU-10d", "WU-11a", "WU-11b",
             "TX-10a", "TX-10b", "WU-8a", "WU-8b", "WU-8c",
             "CNT-14", "IDN-3", "IDN-4"],
    "flow": ["CMP-2a", "CMP-2b", "CMP-3a", "CMP-8a", "CMP-8b", "CMP-14a", "WO-1a",
             "WO-1b", "WO-1c", "WO-13a", "WO-13b", "WR-2a", "WR-2b", "WR-2c", "WO-9c",
             "A11Y-11a", "A11Y-11b", "A11Y-11c"],
    "motion": ["MOT-1a", "MOT-1b", "MOT-2a", "MOT-2b", "MOT-3a", "MOT-4a", "A11Y-5a",
               "A11Y-5b"],
    "pattern": ["LAY-1a", "LAY-1b", "LAY-3a", "LAY-5a", "LAY-6a", "LAY-7a", "LAY-8a",
                "TYP-6a", "TYP-6b", "WP-16a", "WP-16b", "BD-1b", "WP-7b", "CMP-13a",
                "CMP-15a"],
    "polish": ["TYP-2a", "TYP-2b", "TYP-4a", "TYP-4b", "TYP-5a", "TYP-5b", "TYP-7a",
               "TYP-7b", "COL-3a", "COL-3b", "COL-4a", "CMP-12a", "LAY-9a",
               "TOK-1", "TOK-2", "TOK-3", "TYP-1", "TYP-3", "COL-1", "COL-2"],
}

# A product or audience filter that keeps every scoped control. A check does
# not know which product or audience it scans for, so a rule scoped to any of
# them can apply.
ANY_SCOPE = object()

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


class UnknownRuleError(ValueError):
    """Raised when a product names a rule code the catalogue does not have.
    `codes` is the sorted list of unknown codes."""

    def __init__(self, codes):
        self.codes = sorted(codes)
        super().__init__(", ".join(self.codes))


def design_rule_codes(text, controls):
    """The rule codes a product's DESIGN.md names, outside HTML comments.

    Only a token whose prefix is a catalogue category (TOK, CNT, ...) counts as
    a rule code, so prose such as "UTF-8" is not one. Raises UnknownRuleError
    when a code is not in `controls`: a product that names a rule the
    catalogue does not have is a typo or a stale file, and a run that guessed
    past it would apply a rule nobody wrote.
    """
    known = {c["id"] for c in controls}
    prefixes = {cid.rsplit("-", 1)[0] for cid in known}
    codes = {cid for cid in control_ids_in(_HTML_COMMENT_RE.sub("", text))
             if cid.rsplit("-", 1)[0] in prefixes}
    unknown = codes - known
    if unknown:
        raise UnknownRuleError(unknown)
    return codes


def resolve_rules(controls, product=None, audience=DEFAULT_AUDIENCE):
    """The catalogue controls in scope for a product, in catalogue order.

    A control is in scope when its `products` is absent or holds `product`, and
    its `audiences` is absent or holds `audience`. A `products:`-scoped control
    needs a stated product. ANY_SCOPE as the product or the audience keeps every
    control scoped to one. Every L0 control is in scope whatever the filters,
    because L0 is never scoped out. A base rule has no `phase` or `applies_to`
    to filter on, so neither is a filter here (ADR-0003 decision 2).
    """
    selected = []
    for c in controls:
        if c.get("tier") == "L0":
            selected.append(c)
            continue
        if product is not ANY_SCOPE and "products" in c and product not in c["products"]:
            continue
        if audience is not ANY_SCOPE and "audiences" in c and audience not in c["audiences"]:
            continue
        selected.append(c)
    return selected


class RulesUnresolvedError(Exception):
    """Raised when the rules that apply cannot be resolved, because the
    catalogue cannot be read. A check that catches it prints line() and exits
    as a tool failure: it never guesses a tier and never reports a control as
    met."""

    def __init__(self, path):
        self.path = path
        super().__init__(f"cannot read the control catalogue at {path}")

    def line(self, check):
        return (f"ERROR {check}: could not resolve the rules that apply. It cannot "
                f"read the control catalogue at {self.path}. No tier is guessed, "
                f"and every control goes to manual verification. Fix the harness "
                f"install and rerun.")


def rules_that_apply(path=None, product=ANY_SCOPE, audience=ANY_SCOPE):
    """The rules that apply, from the same resolve_rules() the list command
    (scripts/in-scope-rules.py) uses, so a design skill and a check agree.
    Every check reaches the catalogue through here.

    A check scans without knowing the product or the audience, so both default
    to ANY_SCOPE. Raises RulesUnresolvedError when the catalogue cannot be
    read, never an empty list.
    """
    controls = catalog_controls(path)
    if not controls:
        raise RulesUnresolvedError(path or CATALOG_PATH)
    return resolve_rules(controls, product=product, audience=audience)


def rule_tiers(path=None):
    """{rule id: tier} for the rules that apply. Raises RulesUnresolvedError
    when the catalogue cannot be read."""
    return {c["id"]: c["tier"] for c in rules_that_apply(path) if c.get("tier")}


_CATEGORIES_RE = re.compile(r"^  categories:\s*$")
_CATEGORY_RE = re.compile(r"^    ([A-Z][A-Z0-9]*):\s*(.*?)\s*$")


def rule_categories(path=None):
    """(id_to_category, prefix_to_category) for the rules that apply, from the
    catalogue's `meta.categories`. Raises RulesUnresolvedError when the
    catalogue cannot be read, and KeyError when a rule's prefix has no
    category, because a guessed category would scope the wrong records.
    """
    rules = rules_that_apply(path)
    prefix_to_category = {}
    with open(path or CATALOG_PATH, encoding="utf-8") as fh:
        inside = False
        for line in fh:
            if _CATEGORIES_RE.match(line):
                inside = True
                continue
            m = _CATEGORY_RE.match(line) if inside else None
            if not m:
                if inside:
                    break
                continue
            prefix_to_category[m.group(1)] = _catalog_value(m.group(2))
    id_to_category = {}
    for rule in rules:
        prefix = rule["id"].rsplit("-", 1)[0]
        if prefix not in prefix_to_category:
            raise KeyError(
                f"catalog control {rule['id']} has prefix {prefix!r} with no "
                f"meta.categories entry. Fix the catalog (design-catalog-validate.py step 5b)")
        id_to_category[rule["id"]] = prefix_to_category[prefix]
    return id_to_category, prefix_to_category


def l0_subset(controls, tiers=None):
    """The L0 members of `controls`, in the order given. Used to say "this one
    still blocks" when a layer could not verify it."""
    tiers = rule_tiers() if tiers is None else tiers
    return [c for c in controls if tiers.get(c) == "L0"]


_SCOPE_TOKEN_RE = re.compile(
    r"\b([A-Z][A-Z0-9]*)-(\d+(?:\.\.\d+)?(?:/\d+(?:\.\.\d+)?)*)\b"
)
_SCOPE_NA_RE = re.compile(r"\bN/A\b", re.IGNORECASE)
_SCOPE_OUT_RE = re.compile(r"out of scope", re.IGNORECASE)
_SCOPE_BULLET_RE = re.compile(r"^\s*[-*]\s")
_SCOPE_SEGMENT_START_RE = re.compile(r"^\s*(?:[-*]\s|\*\*)")


def control_ids_in(text):
    """Every control id named in `text`, with ranges (`TOK-1..3`) and slash
    lists (`CNT-2/4/7`) expanded to every member. A reversed range is read as
    its span, not as empty: a typo must widen the checked set, never silently
    shrink it.

    Public because a record writes the same notation on both sides of an
    audit: a "Controls in scope" section and a verification-ledger row both
    say `TOK-1..3`. Any check comparing the two must read them with this one
    parser, or a row that covers three controls registers as covering one.
    """
    ids = set()
    for prefix, numbers in _SCOPE_TOKEN_RE.findall(text):
        for part in numbers.split("/"):
            if ".." in part:
                first, second = (int(n) for n in part.split("..", 1))
                low, high = min(first, second), max(first, second)
                span = range(low, min(high, low + 99) + 1)
            else:
                span = [int(part)]
            ids.update(f"{prefix}-{n}" for n in span)
    return ids


_SCOPE_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.;])\s+")
_SCOPE_RUN_BREAK_RE = re.compile(r"[A-Za-z0-9.;]")


def _adjacent_ids(text, stop):
    """Ids in the unbroken run immediately before `stop`. An inline marker
    binds to the ids beside it, not to the whole clause: only punctuation and
    whitespace may sit between the marker and the ids it disclaims, so
    `TOK-1, TOK-2 — dark mode N/A` disclaims nothing (a word breaks the run)
    while `CMP-2/CMP-3: N/A` and `` `CNT-2` — N/A `` disclaim every id."""
    ids, pos = set(), stop
    while True:
        match = None
        for m in _SCOPE_TOKEN_RE.finditer(text[:pos]):
            match = m
        if match is None or _SCOPE_RUN_BREAK_RE.search(text[match.end():pos]):
            return ids
        ids |= control_ids_in(match.group(0))
        pos = match.start()


def scoped_controls(section_body, tiers=None):
    """The control ids a record's "Controls in scope" section puts in scope.

    Records write scope in a shorthand a naive id regex misreads in both
    directions, so this collects an included set and an excluded set and
    returns the difference — exclusion wins when a record says both:

    - Ranges (`TOK-1..3`) and slash lists (`CNT-2/4/7`) expand to every
      member, so no listed control escapes the set.
    - A bold label that says "out of scope" excludes its whole segment and
      every bullet under it, across blank lines, until the next non-bullet
      segment. Anywhere else, "out of scope" excludes only its own sentence,
      so an out-of-scope note cannot take an in-scope list in the same
      paragraph with it.
    - "N/A" excludes only the unbroken run of ids immediately before the
      marker (punctuation and whitespace between them, no words), so an
      inline N/A cannot uncheck the in-scope controls named beside it.

    The result is filtered against the catalogue so a prose token shaped
    like an id (UTF-8) drops out. With `tiers` given as {} the filter is
    skipped rather than emptying the scope; left as None, the tiers come from
    rule_tiers(), which raises when the catalogue is unreadable.
    """
    if not section_body:
        return set()
    # Segments: (text, is_bullet). A bullet or a bold-label line starts a new
    # segment; wrapped continuation lines join it; a blank line closes it.
    segments, current, current_is_bullet = [], [], False
    for line in section_body.splitlines():
        if not line.strip() or _SCOPE_SEGMENT_START_RE.match(line):
            if current:
                segments.append((" ".join(current), current_is_bullet))
                current = []
            if line.strip():
                current = [line.strip()]
                current_is_bullet = bool(_SCOPE_BULLET_RE.match(line))
            continue
        if not current:
            current_is_bullet = False  # a plain line after a blank starts a paragraph
        current.append(line.strip())
    if current:
        segments.append((" ".join(current), current_is_bullet))

    included, excluded = set(), set()
    label_open = False
    for text, is_bullet in segments:
        if is_bullet and label_open:
            excluded |= control_ids_in(text)
            continue
        if not is_bullet:
            label_open = False
        if text.startswith("**") and _SCOPE_OUT_RE.search(text):
            excluded |= control_ids_in(text)  # a label excludes its block
            label_open = True
            continue
        for sentence in _SCOPE_SENTENCE_SPLIT_RE.split(text):
            if _SCOPE_OUT_RE.search(sentence):
                excluded |= control_ids_in(sentence)
                continue
            for marker in _SCOPE_NA_RE.finditer(sentence):
                excluded |= _adjacent_ids(sentence, marker.start())
            included |= control_ids_in(sentence)

    ids = included - excluded
    tiers = rule_tiers() if tiers is None else tiers
    if tiers:
        ids &= set(tiers)
    return ids


class RuleMapError(Exception):
    """Raised when the a11y rule map is missing or unreadable — a
    misconfiguration, not a finding."""


def load_rule_map(path=None):
    """
    Load the rule -> control-id map (`checks/a11y-rule-map.json`). Returns the
    parsed dict with `version`, `rules` (one rule id -> exactly one control
    id) and `layers` (layer name -> the control ids it covers).

    A missing or malformed map is a misconfiguration, never a finding and
    never a silent pass: it raises RuleMapError for the caller to report as an
    operational ERROR.
    """
    if path is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            RULE_MAP_FILENAME)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise RuleMapError(f"cannot read {os.path.basename(path)}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("rules"), dict) \
            or not isinstance(data.get("layers"), dict):
        raise RuleMapError(
            f"{os.path.basename(path)} must be an object with 'rules' and 'layers'")
    for rule, ctl in data["rules"].items():
        if not isinstance(ctl, str):
            raise RuleMapError(f"rule '{rule}' must map to exactly one control id")
    return data


def layer_controls(layer, rule_map=None):
    """
    The control ids a named layer covers, from the rule map's `layers` block.
    Used by a layer that could not run to name the controls going to manual
    verification — a control never silently passes. An unknown layer name is a
    misconfiguration (RuleMapError), not an empty list.
    """
    data = rule_map if rule_map is not None else load_rule_map()
    controls = data["layers"].get(layer)
    if not isinstance(controls, list) or not controls:
        raise RuleMapError(f"no controls listed for layer '{layer}' in {RULE_MAP_FILENAME}")
    return list(controls)


def report_self_test(failures, case_count):
    """
    Print the `SELF-TEST OK (N cases)` / `SELF-TEST FAILED (…)` lines and
    exit with the same codes every check script uses today (0 clean, 1 on
    any failure). Does not return.
    """
    if failures:
        for f in failures:
            print(f)
        print(f"SELF-TEST FAILED ({len(failures)} failures, {case_count} cases run)")
        sys.exit(1)
    print(f"SELF-TEST OK ({case_count} cases)")
    sys.exit(0)


_PROVISIONING_CHILD_ENV = "DX_ASTGREP_PROVISIONING_CHILD"


def astgrep_provisioning_cases(script, target, check_eq):
    """
    Assert one check script's provisioning contract end to end: a missing,
    unreadable or too-old ast-grep prints exactly one ERROR line naming the tool
    and the required floor, exits 1, prints no findings, and never reports
    SELF-TEST OK. A layer that did not run sends its controls to manual
    verification; it never lets a control pass in silence.

    Called from each check script's own --self-test, so the contract is asserted
    where the script is gated. `script` is a filename in checks/ and `target` is a
    path to scan, both relative to checks/. `check_eq(name, want, got)` is the
    caller's assertion helper.

    A no-op inside a child this function spawned, so it can never recurse.
    """
    if os.environ.get(_PROVISIONING_CHILD_ENV):
        return
    name = script[: -len(".py")] if script.endswith(".py") else script

    def run(args, path_dir):
        env = dict(os.environ)
        env["PATH"] = path_dir
        env[_PROVISIONING_CHILD_ENV] = "1"
        proc = subprocess.run(
            [sys.executable, os.path.join(_CHECKS_DIR, script)] + args,
            capture_output=True, text=True, cwd=_CHECKS_DIR, env=env,
        )
        errs = [ln for ln in proc.stdout.splitlines() if ln.startswith("ERROR")]
        return proc, errs

    def shim_dir(tmp, version_line):
        shim = os.path.join(tmp, "ast-grep")
        with open(shim, "w", encoding="utf-8") as fh:
            fh.write(f'#!/bin/sh\necho "{version_line}"\n')
        os.chmod(shim, 0o755)
        return tmp

    with tempfile.TemporaryDirectory(prefix="dx-no-astgrep-") as empty:
        proc, errs = run([target], empty)
        check_eq(f"{name}: missing ast-grep exits 1", 1, proc.returncode)
        check_eq(f"{name}: missing ast-grep prints exactly one ERROR line", 1, len(errs))
        check_eq(
            f"{name}: missing ast-grep names the tool and the floor",
            True,
            bool(errs) and "ast-grep" in errs[0] and ASTGREP_MIN_VERSION_STR in errs[0],
        )
        check_eq(
            f"{name}: missing ast-grep prints no findings",
            [],
            [ln for ln in proc.stdout.splitlines() if "[TOK-" in ln or "[TYP-" in ln],
        )
        proc, _ = run(["--self-test"], empty)
        check_eq(f"{name}: missing ast-grep never reports SELF-TEST OK",
                 (1, False), (proc.returncode, "SELF-TEST OK" in proc.stdout))

    with tempfile.TemporaryDirectory(prefix="dx-old-astgrep-") as tmp:
        proc, errs = run([target], shim_dir(tmp, "ast-grep 0.41.0"))
        check_eq(f"{name}: ast-grep below the floor exits 1", 1, proc.returncode)
        check_eq(
            f"{name}: ast-grep below the floor names both versions",
            True,
            len(errs) == 1 and "0.41.0" in errs[0] and ASTGREP_MIN_VERSION_STR in errs[0],
        )

    with tempfile.TemporaryDirectory(prefix="dx-odd-astgrep-") as tmp:
        proc, errs = run([target], shim_dir(tmp, "sg (unknown build)"))
        check_eq(
            f"{name}: an unreadable ast-grep version is refused",
            True,
            proc.returncode == 1 and len(errs) == 1
            and "cannot read ast-grep version" in errs[0]
            and ASTGREP_MIN_VERSION_STR in errs[0],
        )


def _astgrep_config_failure_cases(check_eq):
    """A broken or missing harness config is refused, never treated as clean."""
    fixture = os.path.join("fixtures", "parity", "known-positive", "declaration.css")
    # A rule file ast-grep cannot parse (exit 8) is named, its stderr forwarded.
    global SGCONFIG_PATH
    real_config = SGCONFIG_PATH
    with tempfile.TemporaryDirectory(prefix="dx-bad-rule-") as bad:
        os.makedirs(os.path.join(bad, "rules"))
        rule_path = os.path.join(bad, "rules", "broken.yml")
        with open(rule_path, "w", encoding="utf-8") as fh:
            fh.write("id: shared-broken-css\nlanguage: css\nseverity: warning\n"
                     "message: m\nrule:\n  notAnAstGrepField: x\n")
        config = os.path.join(bad, "sgconfig.yml")
        with open(config, "w", encoding="utf-8") as fh:
            fh.write("ruleDirs:\n  - rules\n")
        target = os.path.join(bad, "probe.css")
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(".a { color: #fff }\n")
        SGCONFIG_PATH = config
        try:
            astgrep_scan([target], "token-audit")
            raised = None
        except AstGrepError as exc:
            raised = exc
        finally:
            SGCONFIG_PATH = real_config
    check_eq(
        "malformed rule: names the rule path and forwards ast-grep's stderr",
        True,
        raised is not None
        and raised.line.startswith("ERROR token-audit: rule ")
        and raised.line.endswith("is not a valid ast-grep rule, see stderr")
        and "broken.yml" in raised.line
        and "Cannot parse rule" in raised.stderr,
    )

    # A missing config is a loud failure too, never a clean run.
    SGCONFIG_PATH = os.path.join(_CHECKS_DIR, "no-such-sgconfig.yml")
    try:
        astgrep_scan([os.path.join(_CHECKS_DIR, fixture)], "token-audit")
        missing = None
    except AstGrepError as exc:
        missing = exc
    finally:
        SGCONFIG_PATH = real_config
    check_eq(
        "missing config: refused rather than treated as a clean run",
        True,
        missing is not None and "cannot read ast-grep config" in missing.line,
    )


def _self_test():
    failures = []
    case_count = 0

    def check(name, cond):
        nonlocal case_count
        case_count += 1
        if not cond:
            failures.append(f"FAIL {name}")

    def check_eq(name, want, got):
        nonlocal case_count
        case_count += 1
        if want != got:
            failures.append(f"FAIL {name}: want: {want!r}; got: {got!r}")

    # ── scoped_controls ──────────────────────────────────────────────────────
    _scope_tiers = {
        "TOK-1": "L1", "TOK-2": "L1", "TOK-3": "L1", "LAY-1": "L1",
        "LAY-2": "L1", "CNT-2": "L1", "CNT-4": "L1", "A11Y-1": "L0",
    }
    check_eq(
        "scope: plain ids",
        {"TOK-1", "A11Y-1"},
        scoped_controls("`TOK-1`, `A11Y-1`.", _scope_tiers),
    )
    check_eq(
        "scope: range expands to every member",
        {"TOK-1", "TOK-2", "TOK-3"},
        scoped_controls("`TOK-1..3`.", _scope_tiers),
    )
    check_eq(
        "scope: slash list expands to every member",
        {"CNT-2", "CNT-4"},
        scoped_controls("`CNT-2/4`.", _scope_tiers),
    )
    check_eq(
        "scope: an N/A sentence contributes nothing, its neighbours stay",
        {"LAY-2"},
        scoped_controls(
            "**Layout:** `LAY-2`. `LAY-1` N/A — nothing declared.",
            _scope_tiers,
        ),
    )
    check_eq(
        "scope: an out-of-scope block contributes nothing",
        {"TOK-1"},
        scoped_controls(
            "`TOK-1`.\n**Out of scope, stated:** `CNT-2/4`, `LAY-1`.",
            _scope_tiers,
        ),
    )
    check_eq(
        "scope: an excluded bullet does not shadow the list beside it",
        {"TOK-1", "LAY-2"},
        scoped_controls(
            "`TOK-1`, `LAY-2`.\n\n- `CNT-2` — N/A, no prose added.",
            _scope_tiers,
        ),
    )
    check_eq(
        "scope: an inline N/A keeps the in-scope ids beside it",
        {"TOK-1", "LAY-2"},
        scoped_controls(
            "`TOK-1`, `LAY-2` (320 reflow), `LAY-1` N/A — nothing declared.",
            _scope_tiers,
        ),
    )
    check_eq(
        "scope: a multi-sentence out-of-scope block is excluded whole",
        {"TOK-1"},
        scoped_controls(
            "`TOK-1`.\n**Out of scope, stated:** `CNT-2`. `LAY-1` as well.",
            _scope_tiers,
        ),
    )
    check_eq(
        "scope: bullets under an out-of-scope label are excluded too",
        {"TOK-1"},
        scoped_controls(
            "`TOK-1`.\n\n**Out of scope, stated:**\n"
            "- `CNT-2` (no prose)\n- `LAY-1`",
            _scope_tiers,
        ),
    )
    check_eq(
        "scope: exclusion wins when a record says both",
        {"TOK-1"},
        scoped_controls(
            "`LAY-1`, `TOK-1`.\n**Out of scope, stated:** `LAY-1`.",
            _scope_tiers,
        ),
    )
    check_eq(
        "scope: an inline out-of-scope sentence keeps the in-scope list",
        {"TOK-1", "TOK-2"},
        scoped_controls(
            "In scope: `TOK-1`, `TOK-2`. `LAY-1` is out of scope.",
            _scope_tiers,
        ),
    )
    check_eq(
        "scope: a blank line after an out-of-scope label still excludes its bullets",
        {"TOK-1"},
        scoped_controls(
            "`TOK-1`.\n\n**Out of scope, stated:**\n\n"
            "- `CNT-2` (no prose)\n- `LAY-1`",
            _scope_tiers,
        ),
    )
    check_eq(
        "scope: a non-bullet segment closes an out-of-scope label's block",
        {"TOK-1", "LAY-2"},
        scoped_controls(
            "`TOK-1`.\n\n**Out of scope, stated:**\n- `CNT-2`\n\n`LAY-2`.",
            _scope_tiers,
        ),
    )
    check_eq(
        "scope: an N/A after an em dash and a word keeps the ids before it",
        {"TOK-1", "TOK-2"},
        scoped_controls("`TOK-1` and `TOK-2` — dark mode N/A.", _scope_tiers),
    )
    check_eq(
        "scope: an N/A in a parenthesis keeps the list before it",
        {"TOK-1", "TOK-2", "TOK-3"},
        scoped_controls(
            "`TOK-1`, `TOK-2`, `TOK-3` (dark mode N/A).", _scope_tiers,
        ),
    )
    check_eq(
        "scope: an N/A bound by punctuation excludes the whole run",
        {"TOK-1"},
        scoped_controls("`TOK-1`. `CNT-2`/`CNT-4`, `LAY-1`: N/A.", _scope_tiers),
    )
    check_eq(
        "scope: a reversed range widens to its span, never empties",
        {"TOK-1", "TOK-2", "TOK-3"},
        scoped_controls("`TOK-3..1`.", _scope_tiers),
    )
    check_eq(
        "scope: a prose token shaped like an id is filtered by the catalogue",
        {"TOK-1"},
        scoped_controls("`TOK-1`, encoded as UTF-8 text.", _scope_tiers),
    )
    check_eq(
        "scope: an unreadable catalogue skips the filter, not the scope",
        {"TOK-1", "UTF-8"},
        scoped_controls("`TOK-1`, UTF-8.", {}),
    )

    # ── strip_block_comments / ends_in_block_comment ────────────────────────
    check(
        "strip: no comment",
        strip_block_comments("const x = 1;", False) == "const x = 1;",
    )
    check(
        "strip: single-line block comment",
        strip_block_comments("a /* comment */ b", False) == "a  b",
    )
    check(
        "strip: unterminated block comment truncates line",
        strip_block_comments("a /* start of comment", False) == "a ",
    )
    check(
        "strip: continuation line inside comment",
        strip_block_comments("still inside */ after", True) == " after",
    )
    check(
        "strip: continuation line, comment never ends",
        strip_block_comments("still inside, no end", True) == "",
    )
    check(
        "strip: two block comments on one line",
        strip_block_comments("a /*x*/ b /*y*/ c", False) == "a  b  c",
    )
    check("ends: no comment stays false", ends_in_block_comment("plain line", False) is False)
    check(
        "ends: unterminated comment carries state",
        ends_in_block_comment("a /* start", False) is True,
    )
    check(
        "ends: terminated comment clears state",
        ends_in_block_comment("still open */ then closed", True) is False,
    )
    check(
        "ends: continuation line stays open",
        ends_in_block_comment("no terminator here", True) is True,
    )

    # ── iter_target_files: skip policy + extension filter ───────────────────
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "node_modules", "pkg"))
        os.makedirs(os.path.join(td, ".git"))
        os.makedirs(os.path.join(td, "app"))
        with open(os.path.join(td, "node_modules", "pkg", "x.tsx"), "w") as fh:
            fh.write("x")
        with open(os.path.join(td, ".git", "y.tsx"), "w") as fh:
            fh.write("y")
        with open(os.path.join(td, "app", "page.tsx"), "w") as fh:
            fh.write("z")
        with open(os.path.join(td, "app", "notes.md"), "w") as fh:
            fh.write("md")

        found = [
            (kind, os.path.relpath(val, td))
            for kind, val in iter_target_files([td])
        ]
        files_found = {v for k, v in found if k == "file"}
        check(
            "walker: skips node_modules",
            not any("node_modules" in v for v in files_found),
        )
        check("walker: skips .git", not any(".git" in v for v in files_found))
        check(
            "walker: finds matching extension under a normal dir",
            os.path.join("app", "page.tsx") in files_found,
        )
        check(
            "walker: excludes non-target extension",
            os.path.join("app", "notes.md") not in files_found,
        )

        missing = list(iter_target_files([os.path.join(td, "does-not-exist")]))
        check(
            "walker: missing path yields ('missing', path), not an exception",
            missing == [("missing", os.path.join(td, "does-not-exist"))],
        )

    # ── emit_error ────────────────────────────────────────────────────────────
    check(
        "emit_error: canonical shape",
        emit_error("app/page.tsx", 12, "TYP-2", "font size 12px", "use >= 14px")
        == "ERROR app/page.tsx:12 [TYP-2] font size 12px — suggest: use >= 14px",
    )
    check(
        "emit_error: optional second bracket names the rule that fired",
        emit_error("app/x.tsx", 3, "A11Y-2", "not focusable", "add tabIndex",
                   extra="jsx-a11y/interactive-supports-focus")
        == "ERROR app/x.tsx:3 [A11Y-2][jsx-a11y/interactive-supports-focus] "
           "not focusable — suggest: add tabIndex",
    )

    # ── parity_key ───────────────────────────────────────────────────────────
    check_eq("parity key: a finding keeps its file, line, and control ID only",
             ["a.css:3 [TOK-2]", "a.css:4 [TOK-1][waiver-claimed]", "not a finding"],
             [parity_key("ERROR a.css:3 [TOK-2] off-scale spacing 15px — suggest: 14px"),
              parity_key("ERROR a.css:4 [TOK-1][waiver-claimed] raw colour #0064ff — verify"),
              parity_key("not a finding")])

    # ── parse_rules_flag ─────────────────────────────────────────────────────
    valid = {"A11Y-7", "CMP-6"}
    args = ["--rules", "A11Y-7,CMP-6", "some/path"]
    check_eq("parse_rules_flag: list form",
             ({"A11Y-7", "CMP-6"}, ["some/path"]),
             (parse_rules_flag(args, valid), args))
    args = ["--rules=cmp-6", "p"]
    check_eq("parse_rules_flag: = form normalises case",
             ({"CMP-6"}, ["p"]), (parse_rules_flag(args, valid), args))
    check_eq("parse_rules_flag: absent returns None",
             None, parse_rules_flag(["p"], valid))
    try:
        parse_rules_flag(["--rules", "TYP-1", "p"], valid)
        check_eq("parse_rules_flag: rejects an unknown id", "ValueError", "no error")
    except ValueError as exc:
        check_eq("parse_rules_flag: rejects an unknown id", True,
                 "TYP-1" in str(exc) and "A11Y-7" in str(exc))

    # ── rule map ──────────────────────────────────────────────────────────────
    rule_map = load_rule_map()
    check("rule map: version 1", rule_map["version"] == 1)
    check(
        "rule map: one rule maps to exactly one control id",
        all(isinstance(v, str) for v in rule_map["rules"].values()),
    )
    check(
        "layer_controls: the rendered layer names base rules that have a tier",
        bool(layer_controls("axe-rendered", rule_map))
        and set(layer_controls("axe-rendered", rule_map)) <= set(base_rule_tiers()),
    )
    _no_rules = None
    try:
        base_rule_tiers(os.path.join("no", "such", "rules"))
    except RulesUnresolvedError as exc:
        _no_rules = exc
    check("base_rule_tiers: an unreadable rules folder raises, never an empty map",
          _no_rules is not None)
    check(
        "rule_tiers: reads a rule's tier without yaml",
        rule_tiers(SELF_TEST_CATALOG_PATH).get("A11Y-2") == "L0"
        and rule_tiers(SELF_TEST_CATALOG_PATH).get("TOK-1") == "L1",
    )
    _missing = os.path.join("no", "such", "catalog.yaml")
    for _name, _door in (("rules_that_apply", rules_that_apply),
                         ("rule_tiers", rule_tiers),
                         ("rule_categories", rule_categories)):
        _unresolved = None
        try:
            _door(_missing)
        except RulesUnresolvedError as exc:
            _unresolved = exc
        check(f"{_name}: an unreadable catalogue raises, never a guess",
              _unresolved is not None and _unresolved.path == _missing)
    check(
        "rules unresolved: the line says it could not resolve, and guesses no tier",
        RulesUnresolvedError(_missing).line("a-check").startswith(
            "ERROR a-check: could not resolve the rules that apply."),
    )
    check_eq(
        "rules_that_apply: a check keeps the rules scoped to any product",
        True, "IDN-4" in {c["id"] for c in rules_that_apply(SELF_TEST_CATALOG_PATH)},
    )
    check_eq(
        "rules_that_apply: is resolve_rules over the whole catalogue",
        [c["id"] for c in resolve_rules(catalog_controls(), product=ANY_SCOPE,
                                        audience=ANY_SCOPE)],
        [c["id"] for c in rules_that_apply()],
    )
    _by_id, _by_prefix = rule_categories(SELF_TEST_CATALOG_PATH)
    check_eq("rule_categories: a rule takes its prefix's category",
             ("Colour", "Colour"), (_by_id.get("COL-2"), _by_prefix.get("COL")))
    check(
        "l0_subset: keeps only the L0 controls, in order",
        l0_subset(["A11Y-6", "A11Y-2", "A11Y-3"], rule_tiers(SELF_TEST_CATALOG_PATH))
        == ["A11Y-2", "A11Y-3"],
    )
    _by_cid = {c["id"]: c for c in catalog_controls(SELF_TEST_CATALOG_PATH)}
    check_eq("catalog_controls: reads enforced and script",
             ("script", "checks/token-audit.py"),
             (_by_cid["TOK-1"].get("enforced"), _by_cid["TOK-1"].get("script")))
    check(
        "catalog_controls: an unreadable catalogue yields [], never a guess",
        catalog_controls(os.path.join("no", "such", "catalog.yaml")) == [],
    )

    # ── resolve_rules and design_rule_codes ───────────────────────────────────
    _rules = [
        {"id": "A11Y-1", "tier": "L0", "phase": ["verify"], "applies_to": ["page"]},
        {"id": "TOK-1", "tier": "L1", "phase": ["implement", "verify"],
         "applies_to": ["page"]},
        {"id": "MOT-1", "tier": "L1", "phase": ["verify"], "applies_to": ["component"]},
        {"id": "IDN-4", "tier": "L1", "phase": ["verify"], "applies_to": ["page"],
         "products": ["casesync"]},
        {"id": "CNT-1", "tier": "L2", "phase": ["plan"], "applies_to": ["content"],
         "audiences": ["parents"]},
    ]

    def _ids(**kw):
        return [c["id"] for c in resolve_rules(_rules, **kw)]

    check_eq("resolve: a products-scoped rule needs its product stated",
             ["A11Y-1", "TOK-1", "MOT-1"], _ids())
    check_eq("resolve: a products-scoped rule binds its product",
             ["A11Y-1", "TOK-1", "MOT-1", "IDN-4"], _ids(product="casesync"))
    check_eq("resolve: an audience-scoped rule binds its audience",
             ["A11Y-1", "TOK-1", "MOT-1", "CNT-1"], _ids(audience="parents"))
    check_eq("resolve: L0 stays when no product or audience would keep it",
             ["A11Y-1"], [c["id"] for c in resolve_rules(
                 [r for r in _rules if r["id"] in ("A11Y-1", "IDN-4")], product="tw")])

    check_eq("design codes: a code in a comment or prose like UTF-8 is not named",
             {"TOK-1"},
             design_rule_codes("<!-- TOK-99 --> TOK-1 in UTF-8 text", _rules))
    unknown_codes = None
    try:
        design_rule_codes("- TOK-1..3 (L1): any - reason: grid", _rules)
    except UnknownRuleError as exc:
        unknown_codes = exc.codes
    check_eq("design codes: a range naming missing rules raises with each code",
             ["TOK-2", "TOK-3"], unknown_codes)

    # ── base rules and resolve_in_scope ───────────────────────────────────────
    _base = base_rules()
    _by_code = {r["id"]: r for r in _base}
    check("base rules: reads lint rule files and judged MAPPING.md rows",
          bool(_base) and {"lint", "judged"} <= {r["check"] for r in _base})
    check_eq("base rules: every rule has a tier", [],
             [r["id"] for r in _base if r["tier"] not in ("L0", "L1", "L2")])
    check_eq("base rules: every rule has a title", [], [r["id"] for r in _base if not r["title"]])
    check_eq("base rules: a judged rule's detail is its MAPPING.md", "MAPPING.md",
             os.path.basename(_by_code.get("CMP-4a", {}).get("detail", "")))
    check("base rules: an unreadable folder yields [], never a guess",
          base_rules(os.path.join("no", "such", "rules")) == [])
    _redirects = rule_redirects()
    with tempfile.TemporaryDirectory() as td:
        _redirects_fixture = os.path.join(td, "redirects.yaml")
        with open(_redirects_fixture, "w", encoding="utf-8") as fh:
            fh.write("files:\n  CNT-12a.md: cnt/a.md\n"
                     "codes:\n  CNT-12: [CNT-12a, CNT-12b]\n"
                     "notMoved:\n  IDN-4: a reason\n")
        check_eq("redirects: reads the codes map and no other section",
                 {"CNT-12": ["CNT-12a", "CNT-12b"]}, rule_redirects(_redirects_fixture))

    _fixture_rules = [
        {"id": "WR-1a", "tier": "L0"}, {"id": "CNT-12a", "tier": "L2"},
        {"id": "CNT-12b", "tier": "L2"}, {"id": "TYP-2a", "tier": "L1"},
    ]
    _fixture_controls = [{"id": "CNT-12", "tier": "L2"}, {"id": "TOK-2", "tier": "L1"},
                         {"id": "IDN-4", "tier": "L1", "products": ["casesync"]}]
    _fixture_redirects = {"CNT-12": ["CNT-12a", "CNT-12b"]}

    def _scope(**kw):
        return [c["id"] for c in resolve_in_scope(_fixture_rules, _fixture_controls,
                                                  _fixture_redirects, **kw)]

    check_eq("in scope: a redirected control gives way to its rules",
             ["WR-1a", "CNT-12a", "CNT-12b", "TYP-2a", "TOK-2"], _scope())
    check_eq("in scope: a placeholder keeps its product scope",
             ["WR-1a", "CNT-12a", "CNT-12b", "TYP-2a", "TOK-2", "IDN-4"],
             _scope(product="casesync"))
    check_eq("in scope: a dimension keeps its own rules and L0",
             ["WR-1a", "TYP-2a", "TOK-2"], _scope(dimension="polish"))
    check_eq("in scope: select takes an old code, a prefix, and a rule code",
             ["WR-1a", "CNT-12a", "CNT-12b", "TOK-2"], _scope(select=["CNT-12", "TOK"]))
    check_eq("in scope: ignore removes a rule and never an L0 rule",
             ["WR-1a", "CNT-12b", "TYP-2a", "TOK-2"], _scope(ignore=["CNT-12a", "WR-1a"]))
    for _key in ("select", "ignore"):
        _unknown = None
        try:
            _scope(**{_key: ["CNT-99"]})
        except UnknownRuleError as exc:
            _unknown = exc.codes
        check_eq(f"in scope: an unknown code in {_key} raises with the code", ["CNT-99"], _unknown)
    raised_dimension = False
    try:
        _scope(dimension="spacing")
    except ValueError:
        raised_dimension = True
    check("in scope: an unknown dimension raises, never an empty list", raised_dimension)

    with tempfile.TemporaryDirectory() as td:
        presets = os.path.join(td, "presets")
        os.makedirs(presets)
        with open(os.path.join(presets, "teacher.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nname: teacher\nignore:\n  - TX\n  - CNT-12a\n---\n\nProse.\n")
        with open(os.path.join(td, "base.json"), "w", encoding="utf-8") as fh:
            json.dump({"select": ["CNT"], "preset": "teacher"}, fh)
        with open(os.path.join(td, "design-lint.config.json"), "w", encoding="utf-8") as fh:
            json.dump({"extends": ["base.json"], "select": ["TYP-2a"]}, fh)
        _selection = product_selection(td, presets)
        check_eq("selection: extends unions select and carries the preset",
                 (["CNT", "TYP-2a"], "teacher"),
                 (_selection["select"], (_selection["preset"] or {}).get("name")))
        check_eq("selection: reads the preset's ignore block list",
                 ["TX", "CNT-12a"], _selection["ignore"])
        with open(os.path.join(td, "design-lint.config.json"), "w", encoding="utf-8") as fh:
            json.dump({"preset": "glow"}, fh)
        _missing_preset = None
        try:
            product_selection(td, presets)
        except SelectionError as exc:
            _missing_preset = str(exc)
        check("selection: a preset that no file defines raises and names it",
              _missing_preset is not None and "'glow'" in _missing_preset)
        with open(os.path.join(td, "design-lint.config.json"), "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        _bad_json = None
        try:
            product_selection(td, presets)
        except SelectionError as exc:
            _bad_json = str(exc)
        check("selection: a config that is not JSON raises", _bad_json is not None)
        os.remove(os.path.join(td, "design-lint.config.json"))
        check_eq("selection: no config file selects nothing", None, product_selection(td)["config"])

    # Each dimension's rules against the SKILL.md that names them, so the
    # list and the pass cannot drift apart. A pass SKILL.md names a rule by
    # its own code, such as CMP-2a, or names a placeholder control.
    _skills_dir = os.path.join(os.path.dirname(_CHECKS_DIR), "skills", "design")
    for _dimension, _wanted in DIMENSION_RULES.items():
        with open(os.path.join(_skills_dir, f"dx-design-{_dimension}", "SKILL.md"),
                  encoding="utf-8") as fh:
            _text = fh.read()
        _reached = control_ids_in(_text) | set(re.findall(r"\b[A-Z][A-Z0-9]*-\d+[a-z]\b", _text))
        check_eq(f"dimension rules: dx-design-{_dimension} names every rule",
                 [], [c for c in _wanted if c not in _reached])
    _placeholders = {c["id"] for c in placeholder_controls(catalog_controls(), _redirects)}
    check_eq("dimension rules: every code is a base rule or a placeholder control", [],
             [c for ids in DIMENSION_RULES.values() for c in ids
              if c not in _by_code and c not in _placeholders])

    raised_layer = False
    try:
        layer_controls("no-such-layer", rule_map)
    except RuleMapError:
        raised_layer = True
    check("layer_controls: unknown layer is a misconfiguration, not an empty list",
          raised_layer)
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "broken.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        raised_map = False
        try:
            load_rule_map(bad)
        except RuleMapError:
            raised_map = True
        check("load_rule_map: malformed map raises, never returns empty", raised_map)

    # ── ast-grep version floor ────────────────────────────────────────────────
    check_eq("version: reads ast-grep --version output",
             (0, 44, 1), parse_astgrep_version("ast-grep 0.44.1"))
    check_eq("version: reads a bare number", (1, 2, 3), parse_astgrep_version("1.2.3"))
    check_eq("version: unreadable output is None", None, parse_astgrep_version("sg (unknown)"))
    check_eq("version: empty output is None", None, parse_astgrep_version(""))
    check_eq("version: the floor itself passes", True, astgrep_version_ok((0, 44, 1)))
    check_eq("version: above the floor passes", True, astgrep_version_ok((0, 45, 0)))
    check_eq("version: below the floor fails", False, astgrep_version_ok((0, 41, 0)))
    check_eq("version: unreadable fails", False, astgrep_version_ok(None))

    # ── language buckets ──────────────────────────────────────────────────────
    check_eq("bucket: .ts is its own bucket, never tsx", "ts", astgrep_language_for("a.ts"))
    check_eq("bucket: .js aliases to tsx", "tsx", astgrep_language_for("a.js"))
    check_eq("bucket: .vue reaches html", "html", astgrep_language_for("a.vue"))
    check_eq("bucket: an unknown extension has none", None, astgrep_language_for("a.md"))

    # Embedded template interpolations are masked without moving any host
    # coordinate, including nested and multi-line expressions.
    check_eq("template mask keeps width", len("x${c}y"),
             len(_mask_template_interpolations("x${c}y")))
    check_eq("template mask preserves newlines", 2,
             _mask_template_interpolations("${{\n  color: c\n}}").count("\n"))
    quoted_brace = '${() => "}"}'
    masked_quoted_brace = _mask_template_interpolations(quoted_brace)
    check_eq("template mask ignores braces inside strings", (len(quoted_brace), False),
             (len(masked_quoted_brace), "${" in masked_quoted_brace))

    # ── surface_lines: the seam ───────────────────────────────────────────────
    src = ['.a { color: #fff } /* say #000 */']
    cands = [
        {"surface": "style", "line": 1, "column": 6, "end_line": 1, "end_column": 18},
        {"surface": "comment", "line": 1, "column": 20, "end_line": 1, "end_column": 34},
    ]
    check_eq("surface: keeps the candidate span and blanks the rest",
             "     color: #fff                 ", surface_lines(src, cands, ("style",))[1])
    check_eq("surface: a line with no candidate is absent",
             {}, surface_lines(["plain"], [], ("style",)))
    over = [{"surface": "style", "line": 1, "column": 1, "end_line": 2, "end_column": 4}]
    check_eq("surface: a multi-line candidate covers each of its lines",
             {1: "ab", 2: "cde"}, surface_lines(["ab", "cde"], over, ("style",)))

    check_eq("blanked prefix: keeps newlines, blanks everything else",
             "     \n  ", _blanked_prefix("abcde\nfghij\n", 2, 3))
    check_eq("terminated: closes an open declaration list",
             "padding: 15px;", _terminated("padding: 15px"))
    check_eq("terminated: leaves a closed one alone",
             "padding: 15px;", _terminated("padding: 15px;"))
    check_eq("terminated: leaves a braced body alone",
             ".a { color: red }", _terminated(".a { color: red }"))
    clamped = _clamp_to_region(
        {"end_line": 1, "end_column": 15, "text": "padding: 15px;"},
        {"end_line": 1, "end_column": 14},
    )
    check_eq("clamp: an appended semicolon never claims a host character",
             (1, 14, "padding: 15px"),
             (clamped["end_line"], clamped["end_column"], clamped["text"]))

    # ── astgrep_scan guards ───────────────────────────────────────────────────
    check_eq("scan: no scannable file means no ast-grep run and no directory walk",
             [], astgrep_scan(["notes.md"], "token-audit"))

    _astgrep_config_failure_cases(check_eq)

    if failures:
        for f in failures:
            print(f)
        print(f"SELF-TEST FAILED ({len(failures)} failures, {case_count} cases run)")
        sys.exit(1)
    print(f"SELF-TEST OK ({case_count} cases)")
    sys.exit(0)


if __name__ == "__main__":
    if "--self-test" in sys.argv[1:]:
        _self_test()
    else:
        print("Usage: python3 checks/checklib.py --self-test")
        sys.exit(1)
