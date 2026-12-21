#!/usr/bin/env python3
"""
Rendered check — checks/rendered-check.py
Runs axe against a page that is ALREADY OPEN, plus the harness's own page
evaluations for the rules no maintained tool provides. The static
accessibility checks are design-lint rules. This check stays for the live page
until design-lint can open a URL (#539).

The harness never boots the target app
──────────────────────────────────────
No dev server, no static export, no jsdom, in any code path. The app is
already serving or there is no run. `playwright.config.ts`'s `webServer` block
at the site root is the site's own end-to-end config; this check neither reuses
nor imitates it.

It launches no browser either. The design loop's capture step already opens one
at the target viewport (`skills/design/dx-design-execute/verify.md`), so this
check attaches to that session over CDP and hands it back. A standalone run
(`dx-design-critique`, or a re-audit walked from `checks/reaudit-scope.py`) asks
the person for a URL and drives the same open session to it. With no session to
attach to, the layer did not run — which is a NOTE and an exit 0, never a pass.

Python at the CLI boundary, JavaScript only as a driver
───────────────────────────────────────────────────────
Every check in this directory is Python, shares `checklib.py`, and is wrapped
by `detect.py` as a subprocess. So Python owns the CLI, the rule-map lookup,
the three buckets, the ERROR/NOTE lines and the exit code;
`checks/rendered/axe-driver.mjs` only attaches, runs one matrix cell and prints
one JSON object.

The run matrix, fixed
─────────────────────
  cell                   viewport  theme    media            decides
  360-light              360       light    default          target-size, contrast, all mapped rules
  1280-light             1280      light    default          all mapped rules
  360-dark               360       dark     default          contrast in dark, all mapped rules
  1280-dark              1280      dark     default          contrast in dark, all mapped rules
  1280-reduced-motion    1280      default  reduced-motion   A11Y-5a only

Each cell scrolls to the document end in viewport-height steps and back to the
top before axe runs, because axe skips `outsideViewport`. `target-size` is
enabled explicitly (axe ships it off; Lighthouse re-enables it), and the run
names its rules rather than reaching for a `runOnly` tag, which would silently
drop mapped ones. Where a product has no dark mode, the dark cells record
`N/A, product has no dark mode` — a truthful outcome, never a pass.

Coverage
────────
Each finding names the base rule in standards/rules/ that the axe rule or the
page evaluation decides, and carries that rule's tier. a11y-rule-map.json maps
each axe rule to the base rule whose `engine:` field names it. The full table,
with what each rule misses, is COVERAGE below and checks/COVERAGE.md.

  WO-1c     nothing    no axe rule checks a visible focus indicator
  A11Y-11c  nothing    needs interaction; fully manual

Every rule it covers keeps a manual remainder and depends on an open page.

Output
──────
  ERROR <route>:<cell> [<CODE>][<rule>] <tier>: <message> — suggest: <…>
  NOTE  rendered-check: <…>
Exit 0 on a clean run or NOTEs only; exit 1 with ERROR lines on any violation
or malformed waiver marker. Never exit 1 without an ERROR line and never let a
traceback reach stderr: `detect.py` classifies both as a crash, which would
report an uncovered layer as harness breakage.

Usage
─────
  python3 checks/rendered-check.py [--session <name>] [--url <url>]
                                   [--viewports 360,1280] [--themes auto|light|dark|both]
                                   [--json] [--self-test]
"""

# What this check decides, read by `design-catalog-validate.py --write-coverage` into
# checks/COVERAGE.md. Keep it true to the code: the design skills read the
# generated file to know what still needs a manual pass.
COVERAGE = {
    "kind": "rule",
    "note": (
        "Runs axe on a page that is already open, at 360 and 1280 in each "
        "supported theme, plus one reduced-motion cell. Each finding names the "
        "base rule below and its tier. With no open session, every rule below "
        "goes to manual verification. It clicks nothing, so anything behind an "
        "interaction stays manual."
    ),
    "controls": {
        "WP-13a": {
            "covers": "axe `color-contrast` in both themes",
            "misses": (
                "Items axe reports as incomplete, such as text over a "
                "background image or a gradient"
            ),
        },
        "WR-1a": {
            "covers": "axe `label` and the axe `aria-*-name` rules",
            "misses": "Names and labels on controls behind an interaction",
        },
        "WO-18a": {
            "covers": "axe `target-size`, enabled by name, at 360 and 1280",
            "misses": "Targets behind an interaction",
        },
        "A11Y-5a": {
            "covers": (
                "What still moves under reduced-motion emulation, in one cell "
                "at 1280"
            ),
            "misses": "Whether an animation is essential, which is A11Y-5b",
        },
        "WP-1a": {
            "covers": "axe `image-alt` and `svg-img-alt`",
            "misses": "Whether an image is informative or decorative",
        },
        "WP-6a": {
            "covers": "axe `list`, `listitem`, and `heading-order`",
            "misses": "Whether a heading is descriptive",
        },
        "WR-1b": {
            "covers": (
                "The axe role rules, such as `aria-roles` and "
                "`aria-required-attr`, on markup a person can reach"
            ),
            "misses": (
                "Closed overlays, state changes, and hidden markup, which go to"
                " the manual pass"
            ),
        },
        "WR-1c": {
            "covers": (
                "The axe attribute rules, such as `aria-valid-attr`, and any "
                "other `aria-` rule in the installed axe, on markup a person "
                "can reach"
            ),
            "misses": (
                "Closed overlays, state changes, and hidden markup, which go to"
                " the manual pass"
            ),
        },
        "WO-8a": {
            "covers": "axe `document-title`",
            "misses": "Whether a single-page app updates its title for each view",
        },
        "WU-1b": {
            "covers": "axe `html-has-lang`",
            "misses": "Whether the declared language is the right one",
        },
        "WO-7a": {
            "covers": "axe `bypass`, report-only: it never fails the run",
            "misses": "Whether the skip link comes first",
        },
    },
}

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

_CHECKS_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_checklib():
    path = os.path.join(_CHECKS_DIR, "checklib.py")
    spec = importlib.util.spec_from_file_location("_dx_checklib", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checklib = _load_checklib()

# The rule map's layer name for this check.
LAYER = "axe-rendered"

DRIVER = os.path.join(_CHECKS_DIR, "rendered", "axe-driver.mjs")
CSS_PATH_FILE = os.path.join(_CHECKS_DIR, "rendered", "css-path.js")

# The CLI the capture step already uses. It is asked for one thing only: the
# CDP endpoint of the session it has open.
BROWSER_CLI = "agent-browser"

DEFAULT_VIEWPORTS = (360, 1280)
VIEWPORT_HEIGHT = 900
REDUCED_MOTION_VIEWPORT = 1280
REDUCED_MOTION_CELL = f"{REDUCED_MOTION_VIEWPORT}-reduced-motion"

# axe ships target-size off; Lighthouse re-enables it, and WO-18a has no other
# coverage, so it is named here rather than left to the default rule set.
FORCE_ENABLED_RULES = ("target-size",)

# Report-only: WO-7a's finding is printed and counted, but never gates.
REPORT_ONLY_CONTROLS = frozenset({"WO-7a"})

# Same ceiling detect.py puts on a wrapped check: a hung tool is a failure,
# never a silent pass.
DRIVER_TIMEOUT = 180
BROWSER_CLI_TIMEOUT = 30


class DriverError(Exception):
    """The driver could not attach or axe could not run — the same class as no
    page at all, reported as NOTEs and exit 0, never as a crash."""


# ── The page-evaluation registry ───────────────────────────────────────────────
#
# axe has no rule for reduced motion, and #155's SLP-4 and SLP-6 rules are
# bespoke injected-DOM evaluations too. So the runner carries a registry of
# page evaluations beside the axe rules: each declares the control it decides,
# the cells it needs, and one JavaScript expression evaluated in the page that
# returns a list of {selector, message}. Everything else — the finding lines,
# the buckets, the waiver markers, the state restore, the theme loop — applies
# to a registered evaluation exactly as it applies to an axe result.

# Read from css-path.js, the single source axe-driver.mjs reads too — see
# that file's header comment. A divergence here previously left this
# evaluation's sibling elements indistinguishable, dropping distinct
# reduced-motion findings as false duplicates.
with open(CSS_PATH_FILE, encoding="utf-8") as _fh:
    _CSS_PATH_JS = _fh.read()

# The floor below which an animation is effectively instantaneous. The standard
# reduced-motion reset sets `animation-duration: 0.01ms !important`, which is a
# correct response to the media query, not a violation of it — a check never
# blocks on a guess, so the sure cases are the ones that still visibly move.
MIN_MOVING_DURATION_MS = 50

# Whether a given animation is ESSENTIAL is a judgment this evaluation cannot
# make, so that half stays with the evaluator. This reports what is still
# moving under `prefers-reduced-motion`, and names it.
REDUCED_MOTION_JS = """(() => {
  const FLOOR = %d;
  %s
  const findings = [];
  const seen = new Set();
  const add = (el, message) => {
    const selector = cssPath(el);
    const key = selector + "|" + message;
    if (seen.has(key) || findings.length >= 25) return;
    seen.add(key);
    findings.push({ selector, message });
  };
  for (const animation of document.getAnimations()) {
    if (animation.playState !== "running") continue;
    const effect = animation.effect;
    const timing = effect && effect.getTiming ? effect.getTiming() : null;
    const duration = timing ? Number(timing.duration) || 0 : 0;
    if (duration < FLOOR) continue;
    const infinite = timing && timing.iterations === Infinity;
    const target = effect && effect.target ? effect.target : document.documentElement;
    add(target, "animation still running under prefers-reduced-motion (" +
      (infinite ? "looping, " : "") + duration + "ms)");
  }
  const elements = Array.from(document.body ? document.body.querySelectorAll("*") : []).slice(0, 4000);
  for (const el of elements) {
    const box = el.getBoundingClientRect();
    if (!box.width || !box.height) continue;
    const style = getComputedStyle(el);
    if (style.visibility === "hidden" || style.display === "none") continue;
    const animationName = style.animationName;
    const raw = style.animationDuration || "0s";
    const animationDuration = parseFloat(raw) * (raw.trim().endsWith("ms") ? 1 : 1000);
    if (animationName && animationName !== "none" && animationDuration >= FLOOR) {
      add(el, "computed animation-name '" + animationName + "' runs for " +
        animationDuration + "ms under prefers-reduced-motion");
    }
  }
  return findings;
})()""" % (MIN_MOVING_DURATION_MS, _CSS_PATH_JS)

PAGE_EVALUATIONS = (
    {
        "id": "dx/reduced-motion",
        "cells": (REDUCED_MOTION_CELL,),
        "js": REDUCED_MOTION_JS,
    },
)


# ── The run matrix ─────────────────────────────────────────────────────────────

def resolve_themes(requested, dark_supported):
    """The themes to run. `auto` follows the product: light always, dark only
    where a dark layer exists. An explicit `dark` or `both` still runs, and the
    dark cells record N/A where the product has no dark mode — a truthful
    outcome, never a pass."""
    if requested == "light":
        return ["light"]
    if requested == "dark":
        return ["dark"]
    if requested == "both":
        return ["light", "dark"]
    return ["light", "dark"] if dark_supported else ["light"]


def build_cells(viewports, themes):
    """The viewport x theme cells, in a stable order."""
    cells = []
    for width in viewports:
        for theme in themes:
            cells.append({
                "id": f"{width}-{theme}",
                "viewport": {"width": width, "height": VIEWPORT_HEIGHT},
                "theme": theme,
                "media": {},
            })
    return cells


def reduced_motion_cell():
    """One reduced-motion cell, at 1280 in the product's default theme. A11Y-5a
    is neither viewport-dependent nor theme-dependent, so a second one would
    buy nothing."""
    return {
        "id": REDUCED_MOTION_CELL,
        "viewport": {"width": REDUCED_MOTION_VIEWPORT, "height": VIEWPORT_HEIGHT},
        "theme": "default",
        "media": {"reducedMotion": "reduce"},
    }


def build_matrix(viewports, themes):
    """Every cell the run covers: the viewport x theme grid plus the single
    reduced-motion cell."""
    return build_cells(viewports, themes) + [reduced_motion_cell()]


# ── The rule-to-control lookup ─────────────────────────────────────────────────

def axe_rule_ids(rule_map):
    """The axe rule ids the map names, without their `axe/` prefix. The aria
    suite is not here: it is resolved from the installed axe at run time."""
    return [rule[len("axe/"):] for rule in sorted(rule_map["rules"])
            if rule.startswith("axe/")]


def control_for_rule(rule_id, rule_map, aria_rules=()):
    """The control a fired rule belongs to, or None. An `aria-` rule maps to the
    map's `aria_prefix_control` whether or not the harness has seen it before,
    so the suite tracks the installed axe with no harness edit."""
    direct = rule_map["rules"].get(f"axe/{rule_id}")
    if direct:
        return direct
    evaluation = rule_map["rules"].get(rule_id)
    if evaluation:
        return evaluation
    if rule_id.startswith("aria-") or rule_id in aria_rules:
        return rule_map.get("aria_prefix_control")
    return None


# ── Attaching to the page the capture step already opened ──────────────────────

DEFAULT_SESSION = "default"


def live_sessions(runner=None):
    """The capture sessions that already exist, by name.

    This is asked FIRST, and it is the whole reason the runner cannot launch a
    browser by accident: measured on agent-browser 0.29.1, asking for the CDP
    endpoint of a session that does not exist CREATES it, browser and all. So
    the name is checked against this list before any endpoint is requested.
    """
    run_cmd = runner or _run_command
    code, out, _err = run_cmd([BROWSER_CLI, "session", "list", "--json"],
                              timeout=BROWSER_CLI_TIMEOUT)
    if code != 0:
        return []
    try:
        data = json.loads((out or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return []
    sessions = (data.get("data") or {}).get("sessions") if isinstance(data, dict) else None
    return [s for s in sessions if isinstance(s, str)] if isinstance(sessions, list) else []


def resolve_cdp_url(session=None, runner=None, which=None):
    """The CDP endpoint of a live capture session, or None when there is none.

    Asks the CLI the capture step already uses, and only about a session that
    is already listed as live. No CLI, no such session, or no endpoint all mean
    the same thing — the layer did not run, which is a NOTE and an exit 0.
    """
    run_cmd = runner or _run_command
    if (which or shutil.which)(BROWSER_CLI) is None:
        return None
    name = session or DEFAULT_SESSION
    if name not in live_sessions(runner=run_cmd):
        return None
    argv = [BROWSER_CLI, "get", "cdp-url"]
    if session:
        argv += ["--session", session]
    code, out, _err = run_cmd(argv, timeout=BROWSER_CLI_TIMEOUT)
    if code != 0:
        return None
    endpoint = (out or "").strip().splitlines()
    endpoint = endpoint[-1].strip() if endpoint else ""
    if not endpoint.startswith(("ws://", "wss://", "http://", "https://")):
        return None
    return endpoint


def _run_command(argv, timeout, stdin_text=None):
    try:
        proc = subprocess.run(argv, capture_output=True, text=True,
                              input=stdin_text, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return 1, "", f"timed out after {timeout}s"
    except OSError as exc:
        return 1, "", str(exc)


def build_job(cdp_url, url, cell, rule_map):
    """The one JSON object the driver reads. The driver never opens the rule
    map: Python resolves the rules and hands them over."""
    return {
        "cdpUrl": cdp_url,
        "url": url,
        "cell": cell["id"],
        "viewport": cell["viewport"],
        "theme": cell["theme"],
        "media": cell["media"],
        # The reduced-motion cell decides A11Y-5a and nothing else: running axe
        # there again would report every other control's findings a second
        # time, in a cell whose only reason to exist is the media emulation.
        "runAxe": cell["id"] != REDUCED_MOTION_CELL,
        "axeRules": axe_rule_ids(rule_map),
        "ariaPrefix": "aria-",
        "forceEnable": list(FORCE_ENABLED_RULES),
        "evaluations": [
            {"id": ev["id"], "js": ev["js"]}
            for ev in PAGE_EVALUATIONS if cell["id"] in ev["cells"]
        ],
        "waiveAttribute": WAIVE_ATTRIBUTE,
    }


def run_cell(job, node="node", runner=None):
    """Spawn the driver for one cell and return its payload. Any failure to
    attach or run is a DriverError — the same class as no page at all."""
    run_cmd = runner or _run_command
    code, out, err = run_cmd([node, DRIVER], timeout=DRIVER_TIMEOUT,
                             stdin_text=json.dumps(job))
    text = (out or "").strip()
    if not text:
        tail = (err or "").strip().splitlines()
        raise DriverError(tail[-1] if tail else f"driver exited {code} with no output")
    try:
        payload = json.loads(text.splitlines()[-1])
    except ValueError as exc:
        raise DriverError(f"driver output is not readable JSON — {exc}")
    if not payload.get("ok"):
        message = payload.get("error") or "driver did not attach"
        if payload.get("restored") is False:
            message += (f"; browser session was NOT restored after "
                        f"{payload.get('cell')} ({payload.get('restore_error')}) — "
                        f"re-open the page before taking another screenshot")
        raise DriverError(message)
    return payload


# ── Findings ───────────────────────────────────────────────────────────────────

WAIVE_ATTRIBUTE = "data-dx-waive"

# The DOM analogue of the inline `dx-waive <CTL> reason="…"` comment, for a
# layer whose findings have no source file to carry a comment. It is element
# scoped, permanently: a per-URL ignore list would exempt a whole page and hide
# real regressions elsewhere on it, and a register-scoped exemption would make
# a permanent blind spot. Both were considered and declined on the record.
#
#     data-dx-waive="<CODE>[ <CODE>...] reason=<free text to the end>"
#
# <CODE> is a base rule code, such as WP-13a. A removed catalogue code, such as
# A11Y-1, is an ERROR that names the base rules redirects.yaml maps it to.
#
# Two deliberate departures from the inline grammar, and one from the inline
# convention:
#   - No quotes around the reason. The inline form's `reason="…"` cannot survive
#     inside a JSX attribute value that is itself double quoted.
#   - The reason is required here where it is optional inline: a rendered
#     waiver has no surrounding comment or file context to explain itself, so
#     an unexplained one is malformed.
#   - It SUPPRESSES where the inline form downgrades to `[waiver-claimed]` and
#     still exits 1. A downgrade would still fail a repo on its own teaching
#     exhibit, which is the whole problem the ruling solves.
DOM_WAIVE_RE = re.compile(
    r'^\s*(?P<ids>[A-Z0-9]+-\d+[a-z]?(?:\s+[A-Z0-9]+-\d+[a-z]?)*)'
    r'\s+reason=(?P<reason>\S.*?)\s*$'
)

# The bracket a marker error rides when no control id is recoverable. It is not
# a catalogue control and must never be added to catalog.yaml; it exists only so
# the line keeps the parseable finding shape.
WAIVE_MARKER_ID = "DX-WAIVE"


class MarkerError(Exception):
    """A malformed marker. Authored content, so it is an ERROR and it
    suppresses nothing — silently ignoring a broken one either over-suppresses
    or under-suppresses."""


def parse_dom_waiver(value):
    """`(ids, reason)` from a marker's attribute value. `ids` is
    order-preserving and de-duplicated; `reason` is the verbatim tail."""
    match = DOM_WAIVE_RE.match(value or "")
    if not match:
        raise MarkerError(f"does not parse: expected `<CODE>... reason=<text>`, "
                          f"got `{(value or '').strip()}`")
    ids, seen = [], set()
    for cid in match.group("ids").split():
        if cid not in seen:
            seen.add(cid)
            ids.append(cid)
    return ids, match.group("reason")


def read_markers(payload, tiers, cell_id, redirects=None):
    """Turn the driver's raw markers into (suppression, errors, notes).

    `tiers` maps each base rule code to its tier. `redirects` maps a removed
    catalogue code to its base rules. `suppression` maps a node key to the
    codes waived for it; a nested marker's codes union with its enclosing
    marker's, because a node inside both is reported as inside both. Each of
    these is an ERROR and suppresses nothing for that code:

    - A removed catalogue code. The ERROR names the base rules to use instead.
    - An L0 rule. The inline path already refuses an L0 waiver, and the DOM
      form must not become the way around it.
    - A code that is not a base rule.

    With no `redirects`, it reads redirects.yaml."""
    redirects = checklib.rule_redirects() if redirects is None else redirects
    route = payload.get("route") or "/"
    suppression, errors, notes = {}, [], []
    for marker in payload.get("waived") or []:
        selector = marker.get("selector") or "(unknown element)"
        try:
            ids, reason = parse_dom_waiver(marker.get("value"))
        except MarkerError as exc:
            errors.append(checklib.emit_rendered_error(
                route, cell_id, WAIVE_MARKER_ID,
                f"{WAIVE_ATTRIBUTE} on `{selector}` {exc}",
                f"write `{WAIVE_ATTRIBUTE}=\"<CTL-ID> reason=<why>\"`; a rendered "
                f"waiver with no reason explains nothing"))
            continue
        honoured = []
        for cid in ids:
            tier = tiers.get(cid)
            if tier is None and cid in redirects:
                replacements = ", ".join(redirects[cid])
                errors.append(checklib.emit_rendered_error(
                    route, cell_id, cid,
                    f"{WAIVE_ATTRIBUTE} on `{selector}` names {cid}, a removed catalogue "
                    f"code; redirects.yaml maps it to {replacements}",
                    f"name the base rule the waiver is for, one of {replacements}"))
                continue
            if tier is None:
                errors.append(checklib.emit_rendered_error(
                    route, cell_id, cid,
                    f"{WAIVE_ATTRIBUTE} on `{selector}` references an unknown control id",
                    "name a base rule that exists in standards/rules/"))
                continue
            if tier == "L0":
                errors.append(checklib.emit_rendered_error(
                    route, cell_id, cid,
                    f"{WAIVE_ATTRIBUTE} on `{selector}` names an L0 rule; "
                    f"L0 is never waivable",
                    "fix the finding; an L0 rule has no waiver of any kind"))
                continue
            honoured.append(cid)
        if not honoured:
            continue
        for key in marker.get("contains") or []:
            suppression.setdefault(key, set()).update(honoured)
        notes.append(
            f"NOTE  rendered-check: {route}:{cell_id} honoured {WAIVE_ATTRIBUTE} on "
            f"`{selector}` for {', '.join(honoured)} — reason: {reason}")
    return suppression, errors, notes


# The base rules the axe aria rules map to. demote_hidden applies to these.
ARIA_CONTROLS = frozenset({"WR-1b", "WR-1c"})


def node_target(node):
    """axe names a node by a list of selectors, one per frame. The last is the
    selector inside its own document, which is the one a person can act on."""
    target = node.get("target") or []
    if isinstance(target, list) and target:
        return str(target[-1])
    return str(target) if target else "(unknown node)"


def node_key(node):
    """The key the driver reports per-node facts under — axe's own target list,
    which is unique per node including across frames. Compact separators to
    match the driver's `JSON.stringify(node.target)`: json.dumps's default
    ", " after commas diverges from JSON.stringify's bare "," for multi-element
    (frame-nested) targets, silently breaking the key match."""
    return json.dumps(node.get("target") or [], separators=(",", ":"))


def demote_hidden(control, node, hidden_keys):
    """"Visible components only" for the aria rules, enforced by demotion
    rather than selector surgery: the runner opens nothing, so anything
    reachable only through interaction is already out of scope, and an aria
    finding on markup a person cannot currently reach moves into the incomplete
    bucket because axe judged something they cannot see."""
    return control in ARIA_CONTROLS and node_key(node) in set(hidden_keys or ())


def tier_label(code, tiers):
    """The tier prefix of a finding's message, such as `L1: `. Empty when no
    tier is known, which codes_without_tier makes a self-test failure."""
    tier = (tiers or {}).get(code)
    return f"{tier}: " if tier else ""


def translate_violations(payload, rule_map, cell_id, suppression=None, tiers=None):
    """axe's violations become ERROR lines under the base rule each axe rule
    maps to, with that rule's tier at the start of the message. A rule with no
    row is a misconfiguration, not a dropped finding: it is reported as an
    operational ERROR and no code is guessed.

    Returns (errors, demoted): `demoted` carries the findings that moved into
    the incomplete bucket, so nothing is lost on the way out of this one."""
    errors, demoted = [], []
    route = payload.get("route") or "/"
    aria = set(payload.get("aria_rules") or [])
    hidden = payload.get("hidden_nodes") or []
    waived = suppression or {}
    tiers = base_tiers() if tiers is None else tiers
    for rule in payload.get("violations", []):
        rule_id = rule.get("id") or "(unknown rule)"
        control = control_for_rule(rule_id, rule_map, aria)
        for node in rule.get("nodes", []):
            selector = node_target(node)
            if control in waived.get(node_key(node), ()):
                continue  # inside a marker naming this control, for this subtree only
            if control is None:
                errors.append(
                    f"ERROR rendered-check: axe rule '{rule_id}' fired at {route} "
                    f"({cell_id}) on {selector} but has no row in "
                    f"{checklib.RULE_MAP_FILENAME} — add one; no control id is guessed")
                continue
            if demote_hidden(control, node, hidden):
                demoted.append((control, rule_id, selector,
                                "axe judged markup a person cannot currently reach "
                                "(hidden subtree)"))
                continue
            if control in REPORT_ONLY_CONTROLS:
                demoted.append((control, rule_id, selector,
                                "report-only: skip-link-first confirmation stays with "
                                "the manual pass"))
                continue
            errors.append(checklib.emit_rendered_error(
                route, cell_id, control,
                f"{tier_label(control, tiers)}{rule_id} at {selector}",
                (rule.get("help") or "fix per axe " + rule_id),
                extra=rule_id))
    for finding in payload.get("evaluation_findings", []):
        rule_id = finding.get("rule") or "(unknown evaluation)"
        control = control_for_rule(rule_id, rule_map, aria)
        if finding.get("failed"):
            demoted.append((control or "(unmapped)", rule_id,
                            finding.get("selector") or "(no element)",
                            f"page evaluation failed to run ({finding.get('message')})"))
            continue
        if control is None:
            errors.append(
                f"ERROR rendered-check: page evaluation '{rule_id}' has no row in "
                f"{checklib.RULE_MAP_FILENAME} — add one; no control id is guessed")
            continue
        if control in waived.get(f"eval:{rule_id}:{finding.get('selector')}", ()):
            continue
        errors.append(checklib.emit_rendered_error(
            route, cell_id, control,
            f"{tier_label(control, tiers)}{rule_id} at "
            f"{finding.get('selector') or '(no element)'}",
            finding.get("message") or "stop this animation under prefers-reduced-motion",
            extra=rule_id))
    return errors, demoted


def translate_incomplete(payload, rule_map, cell_id, demoted=()):
    """The third bucket, beside violations and passes. axe's `incomplete`
    results are the ones it could not decide, so they are named as items for
    the manual accessibility pass to verify by hand: never dropped, never
    counted as passes, and never gated on. They ride the NOTE channel, which
    `detect.py` collects while keeping exit 0."""
    notes = []
    route = payload.get("route") or "/"
    aria = set(payload.get("aria_rules") or [])
    for rule in payload.get("incomplete", []):
        rule_id = rule.get("id") or "(unknown rule)"
        control = control_for_rule(rule_id, rule_map, aria) or "(unmapped)"
        for node in rule.get("nodes", []):
            notes.append(
                f"NOTE  rendered-check: {route}:{cell_id} [{control}][{rule_id}] "
                f"{node_target(node)} — axe could not decide this one; verify it by "
                f"hand in the manual accessibility pass")
    for control, rule_id, selector, reason in demoted:
        notes.append(
            f"NOTE  rendered-check: {route}:{cell_id} [{control}][{rule_id}] "
            f"{selector} — {reason}; verify it by hand in the manual "
            f"accessibility pass")
    return notes


def inapplicable_notes(payload, rule_map, controls, cell_id):
    """Where every rule mapped to a control came back `inapplicable` for a cell
    — no images on the page, so `image-alt` never applied — that control records
    N/A for the cell with the reason. Recording it as a pass would claim
    coverage the run did not exercise."""
    inapplicable = set(payload.get("inapplicable") or [])
    if not inapplicable:
        return []
    aria = set(payload.get("aria_rules") or [])
    by_control = {}
    for rule in axe_rule_ids(rule_map):
        control = control_for_rule(rule, rule_map, aria)
        by_control.setdefault(control, set()).add(rule)
    for rule in aria:
        by_control.setdefault(rule_map.get("aria_prefix_control"), set()).add(rule)
    notes = []
    for control in controls:
        rules = by_control.get(control)
        if rules and rules <= inapplicable:
            notes.append(
                f"NOTE  rendered-check: {payload.get('route')}:{cell_id} [{control}] "
                f"N/A — every rule mapped to it ({', '.join(sorted(rules))}) was "
                f"inapplicable to this page; not reported as passing")
    return notes


def passes_note(payload, cell_id):
    """Passes are counted, never printed per node: a per-node pass list invites
    reading "axe found nothing here" as "this control is met", which it is not
    — every control this layer covers keeps a manual remainder."""
    count = payload.get("passes_count") or 0
    return [f"NOTE  rendered-check: {payload.get('route')}:{cell_id} — {count} node "
            f"check(s) passed; a pass here is not a control met, since every control "
            f"this layer covers keeps a manual remainder"]


def manual_verification_notes(reason, controls, tiers=None):
    """The did-not-run report: name the reason, name every base rule the layer
    covers, and say that an L0 rule still blocks. A rule is never reported as
    passing by a layer that did not check it."""
    lines = [f"NOTE  rendered-check: did not run — {reason}",
             f"NOTE  rendered-check: {', '.join(controls)} go to manual verification "
             f"(rendered check did not run; not reported as passing)"]
    l0 = checklib.l0_subset(controls, base_tiers() if tiers is None else tiers)
    if l0:
        lines.append(f"NOTE  rendered-check: {', '.join(l0)} are L0 — they block until "
                     f"verified by some path")
    return lines


def dark_mode_na_notes(controls, cells):
    """The product has no dark mode. The dark cells record N/A with the reason
    rather than a pass, and no dark finding is invented."""
    if not cells:
        return []
    return [f"NOTE  rendered-check: {', '.join(cells)} — N/A, product has no dark mode "
            f"(no theme toggle and no .dark or [data-theme=\"dark\"] layer); "
            f"{', '.join(controls)} keep their light-cell result only"]


def restore_notes(payload):
    """The session is handed back as it was found. When it could not be, say so
    loudly enough that the next screenshot is not trusted as evidence."""
    if payload.get("restored", True):
        return []
    return [f"NOTE  rendered-check: the browser session was NOT restored after "
            f"{payload.get('cell')} ({payload.get('restore_error')}) — re-open the "
            f"page before taking any further screenshot"]


# ── The runner ─────────────────────────────────────────────────────────────────

def run(session=None, url=None, viewports=DEFAULT_VIEWPORTS, themes="auto",
        node="node", cdp_resolver=None, cell_runner=None):
    """Run the layer. Returns (exit_code, output_lines, records)."""
    try:
        rule_map = checklib.load_rule_map()
        controls = checklib.layer_controls(LAYER, rule_map)
    except checklib.RuleMapError as exc:
        return 1, [f"ERROR rendered-check: {exc}"], []

    try:
        tiers = base_tiers()
    except checklib.RulesUnresolvedError as exc:
        return 1, [exc.line("rendered-check")], []
    redirects = checklib.rule_redirects()
    resolve = cdp_resolver or resolve_cdp_url
    execute = cell_runner or (lambda job: run_cell(job, node=node))

    cdp_url = resolve(session)
    if cdp_url is None:
        reason = ("no browser session to attach to"
                  if not url else
                  f"no browser session to attach to; {url} was named but nothing has it open")
        return 0, manual_verification_notes(reason, controls, tiers), []

    out, records = [], []
    ran_cells = []
    dark_supported = None

    first_pass = build_cells(viewports, resolve_themes(themes, False))
    payloads = []
    for cell in first_pass:
        try:
            payload = execute(build_job(cdp_url, url, cell, rule_map))
        except DriverError as exc:
            return 0, manual_verification_notes(
                f"axe did not run at {url or 'the open page'} (driver: {exc})",
                controls, tiers), []
        payloads.append(payload)
        ran_cells.append(cell["id"])
        if dark_supported is None:
            dark_supported = bool(payload.get("dark_supported"))

    full = build_cells(viewports, resolve_themes(themes, bool(dark_supported)))
    remaining = [c for c in full if c["id"] not in ran_cells] + [reduced_motion_cell()]
    for cell in remaining:
        try:
            payload = execute(build_job(cdp_url, url, cell, rule_map))
        except DriverError as exc:
            out.append(f"NOTE  rendered-check: {cell['id']} did not run ({exc}) — "
                       f"{', '.join(controls)} go to manual verification for that cell")
            continue
        payloads.append(payload)
        ran_cells.append(cell["id"])

    wanted_dark = [c["id"] for c in build_cells(viewports, ["dark"])]
    if not dark_supported and "dark" in resolve_themes(themes, True) \
            and not any(c in ran_cells for c in wanted_dark):
        out.extend(dark_mode_na_notes(controls, wanted_dark))
        for control in controls:
            for cell_id in wanted_dark:
                records.append({"control": control, "tier": tiers.get(control),
                                "cell": cell_id, "outcome": "n/a",
                                "rule": None, "route": None, "selector": None,
                                "message": "product has no dark mode", "reason": None})

    errors = []
    for payload in payloads:
        cell_id = payload.get("cell")
        suppression, marker_errors, marker_notes = read_markers(payload, tiers, cell_id,
                                                                redirects)
        errors.extend(marker_errors)
        out.extend(marker_notes)
        cell_errors, demoted = translate_violations(payload, rule_map, cell_id,
                                                    suppression, tiers)
        errors.extend(cell_errors)
        out.extend(translate_incomplete(payload, rule_map, cell_id, demoted))
        out.extend(inapplicable_notes(payload, rule_map, controls, cell_id))
        out.extend(passes_note(payload, cell_id))
        out.extend(restore_notes(payload))
        records.extend(payload_records(payload, rule_map, controls, suppression, tiers))

    out = errors + out
    return (1 if errors else 0), out, records


def payload_records(payload, rule_map, controls=(), suppression=None, tiers=None):
    """The in-memory run record, one row per rule decision in a cell. Each row
    names its base rule in `control` and that rule's tier in `tier`. A record
    never says `pass` for a rule the cell did not exercise: the outcomes are
    `violation`, `incomplete`, `n/a` and `not-run`, and the last two both name
    their rule for manual verification."""
    tiers = base_tiers() if tiers is None else tiers
    rows = _payload_rows(payload, rule_map, controls, suppression)
    for row in rows:
        row["tier"] = tiers.get(row["control"])
    return rows


def _payload_rows(payload, rule_map, controls=(), suppression=None):
    route = payload.get("route")
    cell_id = payload.get("cell")
    aria = set(payload.get("aria_rules") or [])
    hidden = payload.get("hidden_nodes") or []
    waived = suppression or {}
    rows = []
    for rule in payload.get("violations", []):
        rule_id = rule.get("id")
        control = control_for_rule(rule_id, rule_map, aria)
        for node in rule.get("nodes", []):
            if control in waived.get(node_key(node), ()):
                continue
            demoted = demote_hidden(control, node, hidden) \
                or control in REPORT_ONLY_CONTROLS
            rows.append({"control": control, "cell": cell_id,
                         "outcome": "incomplete" if demoted else "violation",
                         "rule": rule_id, "route": route, "selector": node_target(node),
                         "message": rule.get("help") or "", "reason": None})
    for rule in payload.get("incomplete", []):
        rule_id = rule.get("id")
        control = control_for_rule(rule_id, rule_map, aria)
        for node in rule.get("nodes", []):
            rows.append({"control": control, "cell": cell_id, "outcome": "incomplete",
                         "rule": rule_id, "route": route, "selector": node_target(node),
                         "message": rule.get("help") or "", "reason":
                         "axe could not decide this one"})
    for finding in payload.get("evaluation_findings", []):
        rule_id = finding.get("rule")
        control = control_for_rule(rule_id, rule_map, aria)
        if finding.get("failed"):
            rows.append({"control": control, "cell": cell_id, "outcome": "not-run",
                         "rule": rule_id, "route": route, "selector": None,
                         "message": finding.get("message") or "page evaluation failed",
                         "reason": "page evaluation failed to run"})
            continue
        if control in waived.get(f"eval:{rule_id}:{finding.get('selector')}", ()):
            continue
        rows.append({"control": control,
                     "cell": cell_id, "outcome": "violation", "rule": rule_id,
                     "route": route, "selector": finding.get("selector"),
                     "message": finding.get("message") or "", "reason": None})
    inapplicable = set(payload.get("inapplicable") or [])
    for control in controls:
        rules = {r for r in axe_rule_ids(rule_map)
                 if control_for_rule(r, rule_map, aria) == control}
        if rules and rules <= inapplicable:
            rows.append({"control": control, "cell": cell_id, "outcome": "n/a",
                         "rule": None, "route": route, "selector": None,
                         "message": "every rule mapped to it was inapplicable to this page",
                         "reason": "not exercised"})
    return rows


def base_tiers():
    """{base rule code: tier} from standards/rules/. Raises
    checklib.RulesUnresolvedError when the rules cannot be read."""
    return checklib.base_rule_tiers()


def codes_without_tier(coverage, tiers):
    """The codes in a COVERAGE declaration that have no tier in `tiers`, in
    declaration order. The self-test fails on any, so the check never reports
    a rule it cannot give a tier."""
    return [code for code in coverage.get("controls", {}) if not tiers.get(code)]


# ── Self-test ──────────────────────────────────────────────────────────────────

PAGE_STUB = os.path.join(_CHECKS_DIR, "fixtures", "rendered", "page-stub.cjs")


def _drive_stub(job, scenario=None):
    """Run the real driver against the stub session in PAGE_STUB. Returns the
    exit code, the stdout lines, the stderr, and the stub's record: the calls
    the driver made, in order, and the session's state before and after."""
    with tempfile.TemporaryDirectory() as td:
        log_path = os.path.join(td, "stub-log.json")
        env = dict(os.environ, DX_STUB_LOG=log_path,
                   DX_STUB_SCENARIO=json.dumps(scenario or {}))
        proc = subprocess.run(["node", "--require", PAGE_STUB, DRIVER],
                              input=json.dumps(job), capture_output=True, text=True,
                              timeout=DRIVER_TIMEOUT, env=env)
        with open(log_path, encoding="utf-8") as fh:
            stub = json.load(fh)
    return proc.returncode, proc.stdout.splitlines(), proc.stderr, stub


def _load_detect():
    """detect.py, loaded by path so the self-test can assert findings against
    the real `_FINDING_RE` that reverse-parses them."""
    path = os.path.join(_CHECKS_DIR, "detect.py")
    spec = importlib.util.spec_from_file_location("_dx_detect", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _axe_payload(cell="1280-light", route="/standards", violations=(), **extra):
    payload = {
        "ok": True, "error": None, "url": f"http://localhost:3000{route}",
        "route": route, "cell": cell,
        "viewport": {"width": 1280, "height": 900}, "axe_version": "4.13.0",
        "dark_supported": True, "violations": list(violations), "incomplete": [],
        "passes_count": 7, "inapplicable": [], "aria_rules": ["aria-allowed-attr"],
        "evaluation_findings": [], "waived": [], "restored": True,
        "restore_error": None,
    }
    payload.update(extra)
    return payload


def _violation(rule_id, selector, help_text="fix it"):
    return {"id": rule_id, "help": help_text,
            "nodes": [{"target": [selector], "html": "<p/>"}]}


def run_self_test():
    failures = []
    case_count = 0

    def check(name, want, got):
        nonlocal case_count
        case_count += 1
        if want != got:
            failures.append(f"FAIL {name}: want: {want!r}; got: {got!r}")

    rule_map = checklib.load_rule_map()
    controls = checklib.layer_controls(LAYER, rule_map)
    # The tiers and the redirects come from the rule files and redirects.yaml
    # directly, not through the check's own lookup, so a case can catch the
    # check reading the wrong source.
    base = {r["id"]: r for r in checklib.base_rules()}
    tiers = {code: r["tier"] for code, r in base.items() if r.get("tier")}
    redirects = checklib.rule_redirects()
    check("the base rules have tiers to check against", True, bool(tiers))
    check("redirects.yaml maps old codes to check against", True, bool(redirects))
    removed_code_re = re.compile(r"\b(?:%s)(?![0-9a-z])" % "|".join(
        re.escape(code) for code in sorted(redirects, key=len, reverse=True)))
    detect = _load_detect()

    # ── the run matrix covers every shape the spec fixed ───────────────────────
    matrix = build_matrix(DEFAULT_VIEWPORTS, ["light", "dark"])
    ids = [c["id"] for c in matrix]
    check("the matrix runs both viewports in both themes",
          ["360-light", "360-dark", "1280-light", "1280-dark"], ids[:4])
    check("the matrix carries exactly one reduced-motion cell",
          [REDUCED_MOTION_CELL], [i for i in ids if "reduced-motion" in i])
    check("the reduced-motion cell runs at 1280 in the default theme",
          (1280, "default"),
          (matrix[-1]["viewport"]["width"], matrix[-1]["theme"]))
    check("the reduced-motion cell is the only one emulating media",
          [REDUCED_MOTION_CELL], [c["id"] for c in matrix if c["media"]])
    check("each cell names the viewport it will apply",
          [360, 360, 1280, 1280], [c["viewport"]["width"] for c in matrix[:4]])
    check("auto themes follow a product with a dark layer",
          ["light", "dark"], resolve_themes("auto", True))
    check("auto themes drop dark where the product has none",
          ["light"], resolve_themes("auto", False))
    check("an explicit theme wins over detection",
          (["dark"], ["light"]), (resolve_themes("dark", False),
                                  resolve_themes("light", True)))

    # ── the job the driver reads ───────────────────────────────────────────────
    job = build_job("ws://x", "http://localhost:3000/standards", matrix[0], rule_map)
    check("target-size is enabled explicitly, since axe ships it off",
          True, "target-size" in job["forceEnable"])
    check("the job names its rules rather than a tag shortcut",
          True, "target-size" in job["axeRules"] and "color-contrast" in job["axeRules"])
    check("the job carries no runOnly tag", True, "tags" not in job)
    check("the job hands the driver the open session, not a URL to launch",
          "ws://x", job["cdpUrl"])
    motion_job = build_job("ws://x", None, reduced_motion_cell(), rule_map)
    check("the reduced-motion cell carries the reduced-motion evaluation",
          ["dx/reduced-motion"], [e["id"] for e in motion_job["evaluations"]])
    check("no other cell runs it", [], job["evaluations"])
    check("the reduced-motion cell emulates reduced motion",
          "reduce", motion_job["media"]["reducedMotion"])
    check("the reduced-motion cell decides A11Y-5 only, so it skips axe",
          (True, False), (job["runAxe"], motion_job["runAxe"]))

    # ── the driver, run against a stub session ────────────────────────────────
    # The stub stands in for the browser, its page, and axe, and logs each call
    # the driver makes. The job asks for a page the session is not on, so the
    # driver navigates and must navigate back.
    stub_job = build_job("ws://stub", "http://localhost:3000/other", matrix[0], rule_map)
    code, out, err, stub = _drive_stub(stub_job, {"minWidth": 400})
    calls = stub["log"]
    names = [entry[0] for entry in calls]
    check("the driver exits 0 and prints one JSON object", (0, 1), (code, len(out)))
    stub_payload = json.loads(out[-1]) if out else {}
    check("the driver reports the cell as run", (True, "360-light"),
          (stub_payload.get("ok"), stub_payload.get("cell")))
    check("the driver loads only the browser and axe, and boots nothing",
          ["@axe-core/playwright", "axe-core", "playwright-core"],
          sorted(entry[1] for entry in calls if entry[0] == "require"))
    check("the driver attaches over CDP to the session it was handed",
          [["connectOverCDP", "ws://stub"]], [e for e in calls if e[0] == "connectOverCDP"])
    check("the driver launches, opens, clicks, and hovers nothing", [],
          [entry[1] for entry in calls if entry[0] == "unexpected"])
    check("the driver follows the job to its page, then back to where it was",
          ["http://localhost:3000/other", stub["before"]["url"]],
          [entry[1] for entry in calls if entry[0] == "goto"])
    check("the driver hands the session back as it found it",
          stub["before"], stub["after"])
    check("the applied viewport is read back from the browser rather than assumed",
          {"width": 400, "height": VIEWPORT_HEIGHT}, stub_payload.get("viewport"))
    # axe skips what is outside the viewport, so the driver scrolls to the
    # document end in viewport-height steps, then back to the top, before axe.
    axe_at = names.index("analyze") if "analyze" in names else len(names)
    end = stub["before"]["scrollHeight"] - VIEWPORT_HEIGHT
    check("the driver scrolls the whole page in steps and back to the top before axe runs",
          list(range(VIEWPORT_HEIGHT, end, VIEWPORT_HEIGHT)) + [end, 0],
          [entry[2] for entry in calls[:axe_at] if entry[0] == "scrollTo"])
    check("axe runs once, against the attached page", [["AxeBuilder", True]],
          [entry for entry in calls if entry[0] == "AxeBuilder"])
    check("the one JSON object is printed after the restore, not before", True,
          "stdout" in names and names.index("stdout") > max(
              (i for i, n in enumerate(names) if n == "setViewportSize"), default=len(names)))

    code, out, err, stub = _drive_stub(stub_job, {"failAnalyze": True})
    failed_payload = json.loads(out[-1]) if out else {}
    check("a driver failure is one JSON object and exit 0, not a stack trace",
          (0, 1, False, False, "axe failed in the stub"),
          (code, len(out), "    at " in err, failed_payload.get("ok"), failed_payload.get("error")))
    check("the driver restores the session on the failure path too",
          stub["before"], stub["after"])

    # ── a violation becomes a finding that names its page and cell ────────────
    payload = _axe_payload(cell="1280-dark", route="/standards/slop",
                           violations=[_violation("color-contrast", ".card > p",
                                                  "Elements must meet contrast")])
    errors, _ = translate_violations(payload, rule_map, payload["cell"])
    check("one violated node becomes one finding", 1, len(errors))
    parsed = detect._FINDING_RE.match(errors[0])
    check("the finding matches detect's finding shape", True, parsed is not None)
    check("the finding names the base rule for contrast", "WP-13a",
          parsed.group("control") if parsed else None)
    check("WP-13a has a tier in its rule file", True, bool(tiers.get("WP-13a")))
    check("the finding carries the tier from the rule file", True,
          bool(parsed) and parsed.group("message").startswith(f"{tiers.get('WP-13a')}: "))
    check("the finding names no removed catalogue code", [],
          removed_code_re.findall(errors[0]))
    contrast_records = [r for r in payload_records(payload, rule_map, controls)
                        if r["rule"] == "color-contrast"]
    check("the record carries the base rule and its tier",
          [("WP-13a", tiers.get("WP-13a"))],
          [(r["control"], r.get("tier")) for r in contrast_records])
    check("the route rides the file half", "/standards/slop",
          parsed.group("file") if parsed else None)
    check("the cell rides the position half", "1280-dark",
          parsed.group("pos") if parsed else None)
    check("the finding names the axe rule that fired", True,
          "[color-contrast]" in errors[0])
    check("the finding names the DOM node", True, ".card > p" in errors[0])
    check("detect keeps the base rule code and asserts no source line",
          ("WP-13a", None, "1280-dark"),
          (lambda f: (f["control"], f["line"], f["position"]))(
              detect.parse_findings("rendered-check", errors)[0]))

    # ── a theme-conditional failure is reported in the theme that has it ──────
    dark_only, _ = translate_violations(
        _axe_payload(cell="1280-dark", violations=[_violation("color-contrast", ".x")]),
        rule_map, "1280-dark")
    light_clean, _ = translate_violations(
        _axe_payload(cell="1280-light"), rule_map, "1280-light")
    check("the dark cell reports WP-13a", True, any("[WP-13a]" in e for e in dark_only))
    check("the light cell reports nothing", [], light_clean)
    check("the finding names the cell that produced it", True,
          ":1280-dark " in dark_only[0])

    # ── target-size fires, which proves the rule was enabled ──────────────────
    targets, _ = translate_violations(
        _axe_payload(cell="360-light", violations=[_violation("target-size", "button.chip")]),
        rule_map, "360-light")
    check("target-size is reported under WO-18a", True, "[WO-18a]" in targets[0])
    check("it is reported from the 360 cell", True, ":360-light " in targets[0])

    # ── the aria suite tracks the installed axe ───────────────────────────────
    unseen = _axe_payload(violations=[_violation("aria-brand-new-rule", "div")],
                          aria_rules=["aria-brand-new-rule"])
    aria_errors, _ = translate_violations(unseen, rule_map, unseen["cell"])
    aria_fallback = rule_map.get("aria_prefix_control")
    check("the aria fallback is a base rule with a tier", True, aria_fallback in tiers)
    check("an aria rule the harness has never seen still maps to the aria fallback",
          True, f"[{aria_fallback}]" in aria_errors[0])
    check("an unmapped non-aria rule is a misconfiguration, not a guess",
          (1, None),
          (lambda e: (len(e), detect._FINDING_RE.match(e[0])))(
              translate_violations(
                  _axe_payload(violations=[_violation("region", "main")]),
                  rule_map, "1280-light")[0]))

    # ── the reduced-motion evaluation is A11Y-5a's only coverage ──────────────
    motion = _axe_payload(cell=REDUCED_MOTION_CELL, evaluation_findings=[
        {"rule": "dx/reduced-motion", "selector": ".hero__orb",
         "message": "animation still running under prefers-reduced-motion (looping)",
         "failed": False}])
    motion_errors, _ = translate_violations(motion, rule_map, motion["cell"])
    check("a still-running animation is reported under A11Y-5a",
          True, "[A11Y-5a]" in motion_errors[0])
    check("the finding names the element that is still moving",
          True, ".hero__orb" in motion_errors[0])
    check("it is reported from the reduced-motion cell",
          True, f":{REDUCED_MOTION_CELL} " in motion_errors[0])
    check("the evaluation looks at both running animations and computed styles",
          True, "getAnimations" in REDUCED_MOTION_JS
          and "animationName" in REDUCED_MOTION_JS)

    # ── a page evaluation that fails to run is a NOTE, not a build-blocking
    # ERROR: the same class as axe itself failing, per the error contract ─────
    failed_eval = _axe_payload(cell=REDUCED_MOTION_CELL, evaluation_findings=[
        {"rule": "dx/reduced-motion", "selector": None,
         "message": "TimeoutError: evaluation timed out", "failed": True}])
    failed_errors, failed_demoted = translate_violations(
        failed_eval, rule_map, failed_eval["cell"])
    failed_notes = translate_incomplete(failed_eval, rule_map, failed_eval["cell"],
                                        failed_demoted)
    check("a failed evaluation raises no ERROR", [], failed_errors)
    check("it is carried to the manual pass as one NOTE instead", 1, len(failed_notes))
    check("the NOTE names the control and the failure", True,
          "[A11Y-5a]" in failed_notes[0]
          and "page evaluation failed to run" in failed_notes[0]
          and "TimeoutError" in failed_notes[0])
    failed_records = payload_records(failed_eval, rule_map, controls)
    check("its record is not-run, naming the control for manual verification",
          [("A11Y-5a", "not-run")],
          [(r["control"], r["outcome"]) for r in failed_records
           if r["rule"] == "dx/reduced-motion"])
    check("a failed evaluation's record never claims a pass", set(),
          {r["outcome"] for r in failed_records} & {"pass"})

    # ── incomplete is the third bucket: named, never dropped, never gating ────
    incomplete_payload = _axe_payload(cell="1280-light", route="/standards", incomplete=[{
        "id": "color-contrast", "help": "Elements must meet contrast",
        "nodes": [{"target": [".hero > p"], "html": "<p/>"}]}])
    inc_errors, _ = translate_violations(incomplete_payload, rule_map, "1280-light")
    inc_notes = translate_incomplete(incomplete_payload, rule_map, "1280-light")
    check("an incomplete result raises no ERROR", [], inc_errors)
    check("it prints as one NOTE", 1, len(inc_notes))
    check("the NOTE names the control, the rule and the selector", True,
          "[WP-13a]" in inc_notes[0] and "[color-contrast]" in inc_notes[0]
          and ".hero > p" in inc_notes[0])
    check("the NOTE sends it to the manual accessibility pass", True,
          "manual accessibility pass" in inc_notes[0])
    inc_records = payload_records(incomplete_payload, rule_map, controls)
    check("its record is an incomplete outcome, never a pass",
          [("WP-13a", "incomplete")],
          [(r["control"], r["outcome"]) for r in inc_records
           if r["rule"] == "color-contrast"])
    check("no record anywhere claims a pass", set(),
          {r["outcome"] for r in inc_records} & {"pass"})

    # ── passes are counted, never printed per node ───────────────────────────
    counted = passes_note(_axe_payload(), "1280-light")
    check("the passes count prints once as a NOTE", 1, len(counted))
    check("it says a pass here is not a control met", True,
          "not a control met" in counted[0])

    # ── an aria finding on markup a person cannot reach is demoted, not gated ─
    hidden_node = {"target": ["#closed-menu > button"], "html": "<button/>"}
    hidden_payload = _axe_payload(
        violations=[{"id": "aria-required-attr", "help": "needs attrs",
                     "nodes": [hidden_node]}],
        hidden_nodes=[node_key(hidden_node)])
    hidden_errors, hidden_demoted = translate_violations(
        hidden_payload, rule_map, hidden_payload["cell"])
    check("an aria finding in a hidden subtree raises no ERROR", [], hidden_errors)
    check("it moves into the incomplete bucket instead", 1, len(hidden_demoted))
    check("the NOTE says why it was demoted", True,
          any("cannot currently reach" in n for n in
              translate_incomplete(hidden_payload, rule_map,
                                   hidden_payload["cell"], hidden_demoted)))
    visible_payload = _axe_payload(
        violations=[{"id": "aria-required-attr", "help": "needs attrs",
                     "nodes": [hidden_node]}])
    visible_errors, _ = translate_violations(visible_payload, rule_map,
                                             visible_payload["cell"])
    check("the same finding on reachable markup still gates", 1, len(visible_errors))

    # ── bypass never gates ───────────────────────────────────────────────────
    bypass_payload = _axe_payload(violations=[_violation("bypass", "body")])
    bypass_errors, bypass_demoted = translate_violations(
        bypass_payload, rule_map, bypass_payload["cell"])
    check("WO-7a raises no ERROR and so cannot make the exit non-zero",
          [], bypass_errors)
    check("WO-7a is still reported, as a report-only NOTE", True,
          any("[WO-7a]" in n for n in translate_incomplete(
              bypass_payload, rule_map, bypass_payload["cell"], bypass_demoted)))
    check("the NOTE leaves skip-link-first confirmation with the manual pass",
          True, any("manual pass" in n for n in translate_incomplete(
              bypass_payload, rule_map, bypass_payload["cell"], bypass_demoted)))

    # ── inapplicable is N/A, not a pass ──────────────────────────────────────
    na_payload = _axe_payload(inapplicable=["image-alt", "svg-img-alt"])
    na_notes = inapplicable_notes(na_payload, rule_map, controls, "1280-light")
    check("a control whose every rule was inapplicable records N/A", 1, len(na_notes))
    check("the N/A names the control and the reason", True,
          bool(na_notes) and "[WP-1a]" in na_notes[0] and "inapplicable" in na_notes[0])
    check("the N/A says it is not a pass", True,
          bool(na_notes) and "not reported as passing" in na_notes[0])
    check("a control with a rule that did apply records no N/A", [],
          inapplicable_notes(_axe_payload(inapplicable=["image-alt"]),
                             rule_map, controls, "1280-light"))

    # ── the DOM marker's grammar ─────────────────────────────────────────────
    def parsed_or_error(value):
        try:
            return parse_dom_waiver(value)
        except MarkerError as exc:
            return (f"MarkerError: {exc}", None)

    check("one id and a reason parse", (["CMP-13a"], "quarantined anti-specimen"),
          parsed_or_error("CMP-13a reason=quarantined anti-specimen"))
    check("several ids ride one attribute, since HTML forbids a duplicate",
          (["CMP-13a", "TYP-7a"], "quarantined anti-specimen"),
          parsed_or_error("CMP-13a TYP-7a reason=quarantined anti-specimen"))
    check("the reason runs verbatim to the end of the value",
          "the before panel of the standards demo, reason= and all",
          parsed_or_error("CMP-13a reason=the before panel of the standards demo, "
                          "reason= and all")[1])
    check("ids are de-duplicated, order preserved", ["TYP-7a", "CMP-13a"],
          parsed_or_error("TYP-7a CMP-13a TYP-7a reason=x")[0])
    for bad, why in [("CMP-13a", "no reason at all"),
                     ("CMP-13a reason=", "an empty reason"),
                     ("reason=x", "no control id"),
                     ("cmp-13a reason=x", "a lowercase id")]:
        raised = False
        try:
            parse_dom_waiver(bad)
        except MarkerError:
            raised = True
        check(f"a marker with {why} is malformed", True, raised)

    # ── a marker skips only its named controls, and only its subtree ─────────
    inside = {"target": [".exhibit p"], "html": "<p/>"}
    outside = {"target": [".sibling p"], "html": "<p/>"}
    exhibit = _axe_payload(
        cell="1280-light", route="/standards",
        violations=[
            {"id": "color-contrast", "help": "contrast",
             "nodes": [inside, outside]},
        ],
        waived=[{"selector": ".exhibit",
                 "value": "CMP-13a TYP-7a reason=quarantined anti-specimen",
                 "contains": [node_key(inside)]}])
    suppression, marker_errors, marker_notes = read_markers(exhibit, tiers, "1280-light")
    check("a well-formed marker raises no ERROR", [], marker_errors)
    check("it records a NOTE naming the element, the ids and the reason", True,
          len(marker_notes) == 1 and ".exhibit" in marker_notes[0]
          and "CMP-13a, TYP-7a" in marker_notes[0]
          and "quarantined anti-specimen" in marker_notes[0])
    check("it waives its named controls for its own subtree only",
          {node_key(inside): {"CMP-13a", "TYP-7a"}}, suppression)
    exhibit_errors, _ = translate_violations(exhibit, rule_map, "1280-light", suppression)
    check("a contrast violation inside the marked subtree is still reported",
          True, any(".exhibit p" in e for e in exhibit_errors))
    check("a contrast violation on a sibling outside it is still reported",
          True, any(".sibling p" in e for e in exhibit_errors))
    check("no page-level or register-level exemption was applied", 2, len(exhibit_errors))
    waived_finding = _axe_payload(
        violations=[{"id": "dx/slp-4-stand-in", "help": "x", "nodes": [inside]}],
        waived=exhibit["waived"])
    supp2, _, _ = read_markers(waived_finding, tiers, "1280-light")
    check("the marker's own controls are the ones it suppresses",
          {"CMP-13a", "TYP-7a"}, supp2.get(node_key(inside)))
    waived_record_payload = _axe_payload(
        violations=[{"id": "target-size", "help": "x", "nodes": [inside]}],
        waived=[{"selector": ".exhibit", "value": "WO-18a reason=fixture",
                 "contains": [node_key(inside)]}])
    record_suppression, _, _ = read_markers(waived_record_payload, tiers,
                                             "1280-light")
    waived_records = payload_records(waived_record_payload, rule_map, controls,
                                      record_suppression)
    check("a waived finding is absent from JSON violation records", [],
          [r for r in waived_records if r["outcome"] == "violation"])

    # ── a nested marker's ids union with the enclosing one's ─────────────────
    nested = _axe_payload(
        violations=[{"id": "color-contrast", "help": "c", "nodes": [inside]}],
        waived=[{"selector": ".exhibit", "value": "CMP-13a reason=outer",
                 "contains": [node_key(inside)]},
                {"selector": ".exhibit .inner", "value": "TYP-7a reason=inner",
                 "contains": [node_key(inside)]}])
    nested_supp, _, _ = read_markers(nested, tiers, "1280-light")
    check("a nested marker unions rather than replaces",
          {"CMP-13a", "TYP-7a"}, nested_supp.get(node_key(inside)))

    # ── a marker that names a base rule waives that rule's finding ───────────
    check("WO-18a is waivable, so the case below tests the waiver", True,
          tiers.get("WO-18a") in ("L1", "L2"))
    base_marker = _axe_payload(
        violations=[{"id": "target-size", "help": "x", "nodes": [inside, outside]}],
        waived=[{"selector": ".exhibit", "value": "WO-18a reason=a fixed-size control",
                 "contains": [node_key(inside)]}])
    base_supp, base_errors, base_notes = read_markers(base_marker, tiers, "1280-light")
    check("a marker naming a base rule raises no ERROR", [], base_errors)
    check("it records the honoured marker", 1, len(base_notes))
    base_findings, _ = translate_violations(base_marker, rule_map, "1280-light", base_supp)
    check("the finding for that rule on that element is waived", [],
          [e for e in base_findings if ".exhibit p" in e])
    check("the same rule on another element is still reported", 1,
          len([e for e in base_findings if ".sibling p" in e]))

    # ── a marker that names a removed code is redirected, never honoured ─────
    removed_marker = _axe_payload(
        violations=[{"id": "color-contrast", "help": "c", "nodes": [inside]}],
        waived=[{"selector": ".exhibit", "value": "A11Y-1 reason=an old marker",
                 "contains": [node_key(inside)]}])
    removed_supp, removed_errors, removed_notes = read_markers(
        removed_marker, tiers, "1280-light")
    check("redirects.yaml maps A11Y-1 to base rules", True, bool(redirects.get("A11Y-1")))
    check("a removed code in a marker is one ERROR", 1, len(removed_errors))
    check("the ERROR names every base rule redirects.yaml maps it to", [],
          [code for code in redirects.get("A11Y-1", [])
           if not any(code in e for e in removed_errors)])
    check("the ERROR is not an unknown-id error", [],
          [e for e in removed_errors if "unknown control id" in e])
    check("it waives nothing", {}, removed_supp)
    check("it records no honoured marker", [], removed_notes)
    removed_findings, _ = translate_violations(removed_marker, rule_map, "1280-light",
                                               removed_supp)
    check("contrast is still reported on that subtree", 1, len(removed_findings))

    # ── an L0 id in a marker is refused ──────────────────────────────────────
    check("WR-1a is L0, so the case below tests the L0 refusal", "L0", tiers.get("WR-1a"))
    l0_marker = _axe_payload(
        violations=[{"id": "label", "help": "c", "nodes": [inside]}],
        waived=[{"selector": ".exhibit", "value": "WR-1a reason=looks fine to me",
                 "contains": [node_key(inside)]}])
    l0_supp, l0_errors, l0_notes = read_markers(l0_marker, tiers, "1280-light")
    check("an L0 id in a marker is one ERROR", 1, len(l0_errors))
    check("the ERROR says L0 is never waivable", True,
          "L0 is never waivable" in l0_errors[0])
    check("the ERROR keeps the parseable finding shape", "WR-1a",
          (lambda m: m.group("control") if m else None)(
              detect._FINDING_RE.match(l0_errors[0])))
    check("it suppresses nothing", {}, l0_supp)
    check("it records no honoured marker", [], l0_notes)
    l0_findings, _ = translate_violations(l0_marker, rule_map, "1280-light", l0_supp)
    check("the label rule is still checked on that subtree", 1, len(l0_findings))

    # ── a malformed or unknown-id marker fails loudly ────────────────────────
    broken = _axe_payload(waived=[
        {"selector": ".a", "value": "CMP-13a", "contains": []},
        {"selector": ".b", "value": "ZZZ-9 reason=x", "contains": []},
        {"selector": ".c", "value": "CMP-13a reason=", "contains": []},
    ])
    broken_supp, broken_errors, _ = read_markers(broken, tiers, "1280-light")
    check("each broken marker produces its own ERROR", 3, len(broken_errors))
    check("a marker with no reason names the marker id, not a control",
          WAIVE_MARKER_ID, detect._FINDING_RE.match(broken_errors[0]).group("control"))
    check("an unknown control id is named as unknown", True,
          "unknown control id" in broken_errors[1])
    check("an empty reason is refused too", True,
          "does not parse" in broken_errors[2])
    check("none of them suppresses anything", {}, broken_supp)
    check("the marker id is not a catalogue control", False,
          WAIVE_MARKER_ID in tiers)

    # ── no page open: the layer did not run, and nothing passed ───────────────
    code, lines, records = run(cdp_resolver=lambda session: None)
    check("no page open exits 0 (a NOTE is never a gate)", 0, code)
    check("no page open prints no ERROR", [], [ln for ln in lines if ln.startswith("ERROR")])
    check("no page open names every rendered-only control", True,
          all(any(c in ln for ln in lines) for c in controls))
    check("no page open routes them to manual verification", True,
          any("manual verification" in ln for ln in lines))
    check("no page open reports every line as a NOTE, never a result", True,
          all(ln.startswith("NOTE") for ln in lines))
    check("no page open says out loud that nothing passed", True,
          any("not reported as passing" in ln for ln in lines))
    check("no page open keeps no records", [], records)
    l0 = [code for code in controls if tiers.get(code) == "L0"]
    check("the layer covers L0 base rules", True, bool(l0))
    blocking = [ln for ln in lines if "block until" in ln]
    check("no page open names every L0 base rule it could not check as blocking",
          [], [code for code in l0 if not any(
              re.search(rf"\b{re.escape(code)}\b", ln) for ln in blocking)])

    # ── a standalone run that was given a URL but has no open page ───────────
    # The person is asked for the URL by the skill; the runner still attaches
    # rather than opening anything, so a URL with nothing serving it is the
    # same honest not-run case, and it says which URL it was given.
    code, lines, _ = run(url="https://example.test/standards",
                         cdp_resolver=lambda session: None)
    check("a named URL with no open page still exits 0", 0, code)
    check("the reason names the URL it was given", True,
          any("https://example.test/standards" in ln for ln in lines))
    check("the controls still fall back to manual verification", True,
          any("manual verification" in ln for ln in lines))
    # ── the runner asks about a session; it never brings one into being ──────
    # Measured on agent-browser 0.29.1: `get cdp-url --session <unknown>`
    # creates that session, browser and all. So the live list is asked first,
    # and an unlisted name never reaches the endpoint call.
    asked = []

    def record_cli(argv, timeout, stdin_text=None):
        asked.append(argv)
        if argv[1:3] == ["session", "list"]:
            return 0, json.dumps({"success": True,
                                  "data": {"sessions": ["default", "verify"]}}), ""
        return 0, "ws://127.0.0.1:9222/devtools/browser/abc\n", ""

    check("the live session list is read from the CLI",
          ["default", "verify"], live_sessions(runner=record_cli))
    def installed(_name):
        return f"/usr/local/bin/{BROWSER_CLI}"

    asked.clear()
    unknown = resolve_cdp_url("no-such-session", runner=record_cli, which=installed)
    check("an unlisted session resolves to no endpoint", None, unknown)
    check("the live list is asked before an unlisted session is refused", True,
          any(argv[1:3] == ["session", "list"] for argv in asked))
    check("and no endpoint was ever requested for it", [],
          [argv for argv in asked if argv[1:3] == ["get", "cdp-url"]])
    asked.clear()
    endpoint = resolve_cdp_url("verify", runner=record_cli, which=installed)
    check("a listed session resolves to its endpoint", True,
          endpoint is not None and endpoint.startswith("ws://"))
    check("the runner never asks the CLI to open anything", False,
          any("open" in argv for argv in asked))
    asked.clear()
    check("with no capture CLI installed, a listed session resolves to no endpoint", None,
          resolve_cdp_url("verify", runner=record_cli, which=lambda _name: None))
    check("with no capture CLI installed, nothing is asked of it", [], asked)

    # ── axe failing is the same class as no page, never a crash ───────────────
    def boom(_job):
        raise DriverError("connectOverCDP refused")

    code, lines, _ = run(cdp_resolver=lambda session: "ws://x", cell_runner=boom)
    check("a driver failure exits 0", 0, code)
    check("a driver failure prints no ERROR", [],
          [ln for ln in lines if ln.startswith("ERROR")])
    check("a driver failure names the reason", True,
          any("connectOverCDP refused" in ln for ln in lines))
    check("detect classifies it as clean rather than a crash", "clean",
          detect.classify_run(code, "\n".join(lines), "")[0])

    # ── the product has no dark mode ──────────────────────────────────────────
    def light_only(job_in):
        return _axe_payload(cell=job_in["cell"], dark_supported=False)

    code, lines, records = run(cdp_resolver=lambda session: "ws://x",
                               cell_runner=light_only, themes="auto")
    check("a product with no dark mode exits 0", 0, code)
    check("the dark cells are recorded N/A, not passed", True,
          any("N/A, product has no dark mode" in ln for ln in lines))
    check("no dark finding is invented", [],
          [ln for ln in lines if ln.startswith("ERROR")])
    check("the dark cells return records", True, len(records) > 0)
    check("the N/A is a record, never a pass", {"n/a"},
          {r["outcome"] for r in records})

    # ── both viewports actually run, read back from the browser ───────────────
    seen = []

    def record_cells(job_in):
        seen.append((job_in["cell"], job_in["viewport"]["width"]))
        return _axe_payload(cell=job_in["cell"], dark_supported=False)

    run(cdp_resolver=lambda session: "ws://x", cell_runner=record_cells, themes="light")
    check("axe ran once at 360 and once at 1280", [360, 1280],
          sorted({w for cell_id, w in seen if "reduced-motion" not in cell_id}))
    check("both cells appear in the run", True,
          {"360-light", "1280-light"} <= {cell_id for cell_id, _ in seen})

    # ── a violation below the fold is caught ─────────────────────────────────
    below_fold = translate_violations(
        _axe_payload(cell="1280-light",
                     violations=[_violation("color-contrast", "footer > small")]),
        rule_map, "1280-light")[0]
    check("a violation the scroll revealed is reported like any other",
          True, len(below_fold) == 1 and "footer > small" in below_fold[0])

    # ── the session is handed back as it was found ───────────────────────────
    unrestored = _axe_payload(restored=False, restore_error="page closed")
    check("an unrestored session is said out loud", True,
          any("NOT restored" in ln for ln in restore_notes(unrestored)))
    check("a restored session says nothing", [], restore_notes(_axe_payload()))

    def failed_and_unrestored(_argv, timeout, stdin_text=None):
        return 0, json.dumps({"ok": False, "error": "axe failed", "cell": "360-light",
                              "restored": False, "restore_error": "page closed"}), ""

    try:
        run_cell({}, runner=failed_and_unrestored)
        boundary_message = ""
    except DriverError as exc:
        boundary_message = str(exc)
    check("an unrestored failure survives the driver boundary", True,
          "NOT restored" in boundary_message and "page closed" in boundary_message)

    # ── a driver failure writes no traceback and stays exit 0 ────────────────
    check("the runner never raises out of a driver failure", True,
          isinstance(run(cdp_resolver=lambda session: "ws://x",
                         cell_runner=boom), tuple))

    # ── the rule map's own integrity for this layer ───────────────────────────
    check("the layer names no removed catalogue code", [],
          removed_code_re.findall(" ".join(controls)))
    # Each axe row maps to the base rule whose `engine:` field names that axe
    # rule, read from the rule files rather than from the map under test.
    engines = {}
    for code, rule in base.items():
        if rule.get("check") != "lint":
            continue
        with open(rule["detail"], encoding="utf-8") as fh:
            engine = str(checklib._frontmatter_fields(fh.read()).get("engine", ""))
        if engine.startswith("axe"):
            for name in re.findall(r"[a-z][a-z0-9-]+", engine[len("axe"):]):
                engines.setdefault(name, set()).add(code)
    axe_rows = {r[len("axe/"):]: c for r, c in rule_map["rules"].items()
                if r.startswith("axe/")}
    check("the map has axe rows to check", True, bool(axe_rows))
    check("each axe row maps to the base rule whose engine names that axe rule", {},
          {r: c for r, c in axe_rows.items() if c not in engines.get(r, set())})
    check("WO-1c is not claimed: no axe rule checks a visible focus indicator",
          False, "WO-1c" in controls)
    check("A11Y-11c is not claimed: it needs interaction", False, "A11Y-11c" in controls)
    check("every control this layer claims has at least one rule or evaluation",
          set(),
          set(controls) - ({c for r, c in rule_map["rules"].items()
                            if r.startswith(("axe/", "dx/"))}
                           | {rule_map.get("aria_prefix_control")}))

    check("every code in COVERAGE has a tier in standards/rules/", [],
          codes_without_tier(COVERAGE, tiers))
    check("the coverage guard names a code that has no tier", ["XX-1a"],
          codes_without_tier({"controls": {"WP-13a": {}, "XX-1a": {}}}, tiers))
    check("the coverage guard has codes to read", True, bool(COVERAGE["controls"]))

    checklib.report_self_test(failures, case_count)


# ── Entry point ────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog="rendered-check.py", add_help=True,
        description="Run axe against a page the capture step already opened.")
    parser.add_argument("--session", help="the capture session to attach to")
    parser.add_argument("--url", help="the page to check, when the session is elsewhere")
    parser.add_argument("--viewports", default="360,1280",
                        help="comma-separated widths (default: 360,1280)")
    parser.add_argument("--themes", default="auto",
                        choices=["auto", "light", "dark", "both"])
    parser.add_argument("--json", action="store_true", help="emit the run records as JSON")
    args = parser.parse_args()

    try:
        viewports = [int(v) for v in args.viewports.split(",") if v.strip()]
    except ValueError:
        print("ERROR rendered-check: --viewports takes comma-separated integers")
        sys.exit(1)
    if not viewports:
        print("ERROR rendered-check: --viewports needs at least one width")
        sys.exit(1)

    code, lines, records = run(session=args.session, url=args.url,
                               viewports=viewports, themes=args.themes)
    if args.json:
        print(json.dumps({"records": records,
                          "output": lines,
                          "exit": code}, indent=2, ensure_ascii=False))
    else:
        for line in lines:
            print(line)
    sys.exit(code)


if __name__ == "__main__":
    if "--self-test" in sys.argv[1:]:
        run_self_test()
    main()
