import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { parse } from "yaml";

/* Each rule the design skills share has its text in one file, and every other
   file names that file. A skill run does the reading, so nothing here can
   exercise a live run. These guard the property that would silently regress
   instead: a second copy of a rule, which a run pays for and which drifts from
   the first. See issue #459. */

const ROOT = process.cwd();
const HARNESS = "plugins/dx-harness";
const DESIGN = `${HARNESS}/skills/design`;
const MECHANICS = `${HARNESS}/procedures/catalogue-mechanics.md`;
const CONTRACT = `${HARNESS}/procedures/return-to-caller.md`;
const REVIEW = `${HARNESS}/procedures/design-review.md`;
const CAPTURE = `${HARNESS}/procedures/capture.md`;
const IMPLEMENT = `${HARNESS}/procedures/implement.md`;
const EXECUTE = `${DESIGN}/dx-design-execute/SKILL.md`;
const VERIFY = `${DESIGN}/dx-design-execute/verify.md`;
const ORCHESTRATOR = `${DESIGN}/dx-design/SKILL.md`;
const PATTERN = `${DESIGN}/dx-design-pattern/SKILL.md`;
const PASS = `${DESIGN}/dx-design-critique/pass.md`;
const CRITIQUE = `${DESIGN}/dx-design-critique/critique.md`;
const CRITIQUE_SKILL = `${DESIGN}/dx-design-critique/SKILL.md`;
const CRITIQUE_REPORT = `${DESIGN}/dx-design-critique/report.md`;
const LANGUAGE = `${DESIGN}/dx-design-language/SKILL.md`;
const WALKTHROUGH = `${DESIGN}/dx-design-language/walkthrough.md`;
const EXECUTE_PLAN = `${DESIGN}/dx-design-execute/references/plan.md`;
const EXECUTE_IMPLEMENT = `${DESIGN}/dx-design-execute/references/implement.md`;
const COPY = `${DESIGN}/dx-design-copy/SKILL.md`;
const IDN3 = `${HARNESS}/standards/controls/idn-3.md`;

/* A missing file throws, so a negative assertion cannot pass on it. */
function read(file: string) {
  return fs.readFileSync(path.join(ROOT, file), "utf8");
}

function flat(file: string) {
  return read(file).replace(/\s+/g, " ");
}

/* Every markdown file a design run can read: the design skills, the reviewer
   agent, and the shared procedures. Evals are test data, not run text. */
function runFiles(extra: string[] = []): string[] {
  const out: string[] = [];
  const walk = (dir: string) => {
    for (const entry of fs.readdirSync(path.join(ROOT, dir), { withFileTypes: true })) {
      const rel = `${dir}/${entry.name}`;
      if (entry.isDirectory()) {
        if (entry.name !== "evals") walk(rel);
      } else if (entry.name.endsWith(".md")) {
        out.push(rel);
      }
    }
  };
  for (const dir of [DESIGN, `${HARNESS}/agents`, `${HARNESS}/procedures`, ...extra]) walk(dir);
  return out.sort();
}

/* The run files whose flattened text matches a pattern. */
function holders(pattern: RegExp, files = runFiles()) {
  return files.filter((file) => pattern.test(flat(file)));
}

/* A markdown section from its heading to the next heading of the same level
   or higher. */
function section(text: string, heading: string) {
  const start = text.indexOf(heading);
  if (start === -1) return "";
  const level = heading.match(/^#+/)?.[0].length ?? 2;
  const rest = text.slice(start + heading.length);
  const next = rest.search(new RegExp(`\\n#{1,${level}} `));
  return heading + (next === -1 ? rest : rest.slice(0, next));
}

/* The run files that name every id in a set. */
function namingAll(ids: string[]) {
  return runFiles().filter((file) => {
    const text = read(file);
    return ids.every((id) => new RegExp(`\\b${id}\\b`).test(text));
  });
}

/* The rule sets come from the rule list and redirects.yaml, not from the files
   under test. The L0 floor is every L0 rule on the list. The layout-controls
   block is the LAY rules that the LAY controls map to. */
const LIST = spawnSync("python3", [path.join(ROOT, HARNESS, "scripts/in-scope-rules.py"),
  fs.mkdtempSync(path.join(os.tmpdir(), "shared-rules-"))], { cwd: ROOT, encoding: "utf8" });
const L0 = [...(LIST.stdout ?? "").matchAll(/^- ([A-Z][A-Z0-9]*-\d+[a-z]?) \(L0,/gm)].map((m) => m[1]);
const codes: Record<string, string[]> = parse(read(`${HARNESS}/standards/rules/redirects.yaml`)).codes;
const LAY = Object.entries(codes)
  .filter(([control]) => control.startsWith("LAY-"))
  .flatMap(([, rules]) => rules.filter((rule) => rule.startsWith("LAY-")));

/* A part of the return-to-caller contract that a copy outside it carried:
   the payload field lists and the mode token's mechanics. */
const PAYLOAD = [
  { name: "the build input", pattern: /granted waivers and the L1 approver/i },
  { name: "the review bundle", pattern: /the waivers applied/i },
  { name: "the pass input", pattern: /capture set,? and (its|this pass's|that pass's) subset/i },
  { name: "the pass handoff", pattern: /the mode token, the accepted findings, and the design.ticket reference/i },
  { name: "the interview suppression", pattern: /same question twice/i },
  { name: "who spawns the reviewer", pattern: /spawns? the design reviewer once/i },
];

describe("the rule sets the tests compare against", () => {
  it("come from the rule list and redirects.yaml", () => {
    expect(LIST.status, LIST.stderr).toBe(0);
    expect(L0.length, "the rule list has no L0 rule").toBeGreaterThan(0);
    expect(LAY.length, "redirects.yaml maps no LAY control to a LAY rule").toBeGreaterThan(0);
  });
});

/* Each rule has its text in one file, and every other file that needs it
   names that file. */
describe("one copy of each rule", () => {
  /* The L0 floor is the L0 set of the rule list, so no run file types it out. */
  it("no run file lists the whole L0 floor", () => {
    expect(namingAll(L0), "these files type out the L0 floor").toEqual([]);
  });

  /* The pattern pass names the LAY rules as its dimension subset, which
     checklib's DIMENSION_RULES self-test holds it to. That is the one copy. */
  it("only the pattern pass lists the whole layout-controls block", () => {
    expect(namingAll(LAY), "these files type out the layout controls").toEqual([PATTERN]);
  });

  it("the capture mechanism order is only in the critique", () => {
    expect(holders(/Claude-in-Chrome/), "the mechanism order has more than one copy").toEqual([CRITIQUE]);
  });

  it("verify points at the critique for the mechanism order", () => {
    expect(flat(VERIFY), `${VERIFY} does not name critique.md`).toContain("critique.md");
  });

  it("the async evidence gate (EVD-1) is only in the design review procedure", () => {
    expect(holders(/the success state,? and the error state/i), "EVD-1 has more than one copy").toEqual([REVIEW]);
  });

  it("verify points at the design review procedure for EVD-1", () => {
    expect(flat(VERIFY), `${VERIFY} does not send EVD-1 to design-review.md`).toMatch(
      /EVD-1[^.]*design-review\.md|design-review\.md[^.]*EVD-1/,
    );
  });

  it.each(PAYLOAD)("$name is only in the return-to-caller contract", ({ pattern }) => {
    expect(read(CONTRACT).length, `${CONTRACT} is missing or empty`).toBeGreaterThan(0);
    expect(holders(pattern), "the payload has more than one copy").toEqual([CONTRACT]);
  });

  it.each([EXECUTE, ORCHESTRATOR, PASS, CAPTURE])("%s names the return-to-caller contract", (file) => {
    expect(flat(file), `${file} does not name return-to-caller.md`).toContain("return-to-caller.md");
  });
});

/* A skill gets the L0 floor from the catalogue by tier, and the skill text
   names no L0 rule. A file that names one L0 rule for its own
   reason, such as the flow pass naming CMP-2, is not a copy of the floor.
   dx-design-execute names L0 rules as examples of what a small change still
   triggers, so "no run file lists the whole L0 floor" is its check. */
describe("a skill reads the L0 floor from the catalogue", () => {
  it.each([PASS, IMPLEMENT])("%s names no L0 rule", (file) => {
    expect(L0.length, "the rule list has no L0 rule").toBeGreaterThan(0);
    const named = L0.filter((id) => new RegExp(`\\b${id}\\b`).test(read(file)));
    expect(named, `${file} names L0 rules`).toEqual([]);
  });

  it.each([EXECUTE, PASS, CAPTURE])("%s takes the floor from the catalogue mechanics", (file) => {
    expect(flat(file), `${file} does not name the catalogue mechanics`).toContain("catalogue-mechanics.md");
  });
});

/* dx-design-setup asks before it installs a tool. setup.md holds that rule,
   and SKILL.md sends the run there. See issue #501. */
describe("the install-consent rule is stated once, in setup.md", () => {
  const SETUP = `${DESIGN}/dx-design-setup/setup.md`;

  it.each([/ask before (you )?install/i, /install nothing/i, /missing, not installed/i])("only setup.md holds %s", (phrase) => {
    expect(holders(phrase), "the consent rule has a copy outside setup.md, or none in it").toEqual([SETUP]);
  });
});

/* Each run file that names a section of a run file by its title, or links to
   one by its anchor, lands on a heading that exists. */
describe("a section reference lands on a heading", () => {
  const files = runFiles([`${HARNESS}/skills/engineering`]);

  /* Heading titles, plus bold labels that open a paragraph, which a reference
     can name in the same way. */
  function titles(file: string) {
    const text = read(file);
    return [
      ...[...text.matchAll(/^#{1,6} (.+)$/gm)].map((m) => m[1].trim()),
      ...[...text.matchAll(/^\*\*([^*]+)\*\*/gm)].map((m) => m[1].replace(/[.:]$/, "").trim()),
    ];
  }

  /* GitHub's anchor for a heading. */
  function slug(title: string) {
    return title.toLowerCase().replace(/[^\w\- ]/g, "").replace(/ /g, "-");
  }

  /* `"Gates" in \`SKILL.md\``, `"Two ways in"`, and `[text](file.md#anchor)`. */
  function references(file: string) {
    const text = read(file).replace(/\s+/g, " ");
    const dir = path.dirname(file);
    const out: { target: string; name: string; anchor: boolean }[] = [];
    for (const m of text.matchAll(/"([A-Z][^"]{2,60})" in `([^`]+\.md)`/g)) {
      out.push({ target: path.join(dir, m[2]), name: m[1], anchor: false });
    }
    for (const m of text.matchAll(/\b(?:from|in|see) "([A-Z][^"]{2,60})"(?! in `)/g)) {
      out.push({ target: file, name: m[1], anchor: false });
    }
    for (const m of text.matchAll(/\]\(([^)#\s]*)#([^)\s]+)\)/g)) {
      out.push({ target: m[1] ? path.join(dir, m[1]) : file, name: m[2], anchor: true });
    }
    return out;
  }

  const refs = files.flatMap((file) => references(file).map((ref) => ({ file, ...ref })));

  it("the run files hold section references", () => {
    expect(refs.length, "no run file names a section").toBeGreaterThan(0);
  });

  it("every reference names a heading in its target file", () => {
    const broken = refs
      .filter(({ target, name, anchor }) => {
        const found = titles(target);
        return anchor ? !found.some((t) => slug(t) === name) : !found.some((t) => t.startsWith(name));
      })
      .map(({ file, target, name }) => `${file} -> ${target}: "${name}"`);
    expect(broken, "these references name no heading in their target").toEqual([]);
  });
});

/* The five passes each carried a copy of the procedure block that pass.md
   holds. pass.md is the one copy, and each pass names it. See issues #504
   and #538. */
describe("the pass procedure is stated once, in pass.md", () => {
  const PASSES = ["copy", "pattern", "polish", "flow", "motion"].map((p) => `${DESIGN}/dx-design-${p}/SKILL.md`);

  it("pass.md sends an uncovered gap to a rule proposal", () => {
    expect(flat(PASS)).toMatch(/rule-proposal\.md/);
  });

  it("only pass.md says where accepted findings go and who owns the back half", () => {
    expect(holders(/plan approval, implement, design review, and verify/i), "the back half has more than one copy").toEqual([PASS]);
  });

  it("only pass.md says an uncovered gap becomes a rule proposal", () => {
    const gap = /Uncovered gaps become rule proposals/i;
    expect(holders(gap), "the gap rule has more than one copy").toEqual([PASS]);
  });

  it.each(PASSES)("%s names pass.md", (file) => {
    expect(read(file), `${file} does not name pass.md`).toMatch(/pass\.md/);
  });
});

/* Approval on the design ticket is explained once in dx-design-critique. See
   issue #505. */
describe("the critique explains approval on the ticket in SKILL.md", () => {
  it("only SKILL.md says how the human approves by S-number", () => {
    expect(holders(/(replies|approves?)[^.]*S-numbers?|S-numbers?[^.]*approv/i), "the approval rule has another copy").toEqual([CRITIQUE_SKILL]);
  });

  /* `not accepted` is also a finding status in pass.md and the ticket
     procedure, so this rule is held to the critique's own files. */
  it("only SKILL.md sets the not accepted state among the critique files", () => {
    const files = [CRITIQUE_SKILL, CRITIQUE, CRITIQUE_REPORT];
    expect(holders(/not accepted/i, files), "the not accepted rule has another copy").toEqual([CRITIQUE_SKILL]);
  });
});

/* See issue #505. */
describe("dx-design-language states each rule once", () => {
  it("only SKILL.md says the skill never writes product code", () => {
    expect(holders(/never write (product |the )?code/i), "the no-code rule has another copy").toEqual([LANGUAGE]);
  });

  it("only walkthrough.md carries the first-run and re-run passes and the rejected-line rule", () => {
    expect(holders(/single-section edit/i), "the re-run pass has another copy").toEqual([WALKTHROUGH]);
    expect(holders(/past a rejected line/i), "the rejected-line rule has another copy").toEqual([WALKTHROUGH]);
  });
});

/* The dx-design-execute gates are stated in the Gates section of SKILL.md,
   and the phase files link to it. See issue #500. */
describe("the dx-design-execute gates are stated once", () => {
  const GATES = `${EXECUTE} (Gates section)`;
  const gates = section(read(EXECUTE), "## Gates");

  /* Phrases that state a gate rather than point at one. */
  const GATE_STATEMENTS = [
    { name: "the approval forms in return-to-caller mode", pattern: /only these forms count as approval|payload carries (a real|an) approval/i },
    { name: "the branch guard in both modes", pattern: /branch guard.{0,80}both modes|both modes.{0,80}branch guard/i },
    { name: "the stop-once rule", pattern: /never stop twice|exactly one stop at plan approval/i },
    { name: "the no-output-while-failing rule", pattern: /do not present output to the user while/i },
  ];

  it.each(GATE_STATEMENTS)("$name is stated in the Gates section only", ({ pattern }) => {
    expect(gates.length, `${EXECUTE} has no Gates section`).toBeGreaterThan(0);
    const texts = [
      { file: GATES, text: gates },
      ...runFiles().map((file) => ({ file, text: file === EXECUTE ? read(EXECUTE).replace(gates, "") : read(file) })),
    ];
    const found = texts.filter(({ text }) => pattern.test(text.replace(/\s+/g, " "))).map(({ file }) => file);
    expect(found, "the gate is restated outside the Gates section, or missing from it").toEqual([GATES]);
  });

  it.each([EXECUTE_PLAN, EXECUTE_IMPLEMENT, VERIFY])("%s links to the Gates section", (file) => {
    expect(flat(file), `${file} does not send the run to the Gates section`).toMatch(/"Gates" in `(\.\.\/)?SKILL\.md`/);
  });
});

/* The per-product tone has one home, the IDN-3 detail file. See issue #502. */
describe("the per-product tone is stated once, in idn-3.md", () => {
  const files = runFiles([`${HARNESS}/standards/controls`]);

  it.each(["command centre", "quietly confident"])("only idn-3.md holds the register phrase %s", (phrase) => {
    expect(holders(new RegExp(phrase, "i"), files), "the register has another copy").toEqual([IDN3]);
  });

  it("the copy skill links to idn-3.md", () => {
    expect(read(COPY), `${COPY} does not link to idn-3.md`).toMatch(/\]\(\.\.\/\.\.\/\.\.\/standards\/controls\/idn-3\.md\)/);
  });
});

/* A writer and a reviewer judge a test by one standard. test-standards.md
   holds each item once, and the skills on both sides link to it, so the two
   halves cannot drift apart. Each pattern matches the rule's claim rather
   than one example word, because the copy this replaced in dx-write-tests
   was a paraphrase ("asserts a function was called"). A pattern may span a
   sentence break, as the README's old skip rule did. See issue #649. */
describe("the test quality standard is stated once, in test-standards.md", () => {
  const STANDARD = `${HARNESS}/procedures/test-standards.md`;
  const ENGINEERING = `${HARNESS}/skills/engineering`;
  const TESTS_README = "tests/README.md";

  /* Every markdown file a skill run can read, across both skill groups, plus
     the repository's own test rules, which link to the standard. */
  function standardReaders(): string[] {
    const out: string[] = [TESTS_README];
    const walk = (dir: string) => {
      for (const entry of fs.readdirSync(path.join(ROOT, dir), { withFileTypes: true })) {
        const rel = `${dir}/${entry.name}`;
        if (entry.isDirectory()) {
          if (entry.name !== "evals") walk(rel);
        } else if (entry.name.endsWith(".md")) {
          out.push(rel);
        }
      }
    };
    for (const dir of [`${HARNESS}/skills`, `${HARNESS}/agents`, `${HARNESS}/procedures`]) walk(dir);
    return out.sort();
  }

  const ITEMS = [
    { item: "mock-only assertion", pattern: /\b(mock|spy|logger|function|method|stub)s?\b[^.]{0,40}\b(was|were|is|are|been|got) called\b/i },
    { item: "no behaviour assertion", pattern: /\b(no error (was|is) thrown|nothing (was )?thrown|nothing threw|(value|result) is defined)\b/i },
    { item: "snapshot only", pattern: /\b(only[^.]{0,40}\bsnapshot|snapshot only)\b/i },
    { item: "a missing file throws", pattern: /\b(missing|absent|nonexistent) file\b[^.]{0,40}\b(throws?|empty)\b/i },
    { item: "a loop has a non-empty guard", pattern: /\bnon-?empty (guard|check)\b/i },
    { item: "a negative assertion has proof of the run", pattern: /\b(negative assertion|proof that the (run|check|scan) (happened|ran))\b/i },
    { item: "a case without its tool skips", pattern: /\bskips?\b.{0,80}\b(not|never) pass/i },
  ];

  it("the readers include the standard", () => {
    expect(standardReaders(), `${STANDARD} is not a run file`).toContain(STANDARD);
  });

  it.each(ITEMS)("only the standard states: $item", ({ pattern }) => {
    expect(flat(STANDARD).length, `${STANDARD} is missing or empty`).toBeGreaterThan(0);
    const files = standardReaders().filter((file) => pattern.test(flat(file)));
    expect(files, "the item has a copy outside the standard, or none in it").toEqual([STANDARD]);
  });

  it.each([
    `${ENGINEERING}/dx-code-review-contract/references/contract-angles.md`,
    `${ENGINEERING}/dx-code-review-contract/references/issue-and-test-plan-check.md`,
    `${ENGINEERING}/dx-write-tests/SKILL.md`,
    `${ENGINEERING}/dx-implement-issue/SKILL.md`,
    TESTS_README,
  ])("%s links to the standard", (file) => {
    expect(flat(file), `${file} does not name test-standards.md`).toContain("test-standards.md");
  });
});

/* The rule for deriving a surface assessment from acceptance criteria has one
   home, so the judgment call cannot have two copies that disagree. See issue
   #318. */
describe("the surface derivation rule is stated once, in surface-assessment.md", () => {
  const SURFACE = `${HARNESS}/procedures/surface-assessment.md`;
  const files = runFiles([`${HARNESS}/skills/engineering`]);

  it.each([/what the criterion makes observable/i, /one surface can make it observable/i])("only surface-assessment.md holds %s", (phrase) => {
    expect(holders(phrase, files), "the derivation rule has a copy outside surface-assessment.md, or none in it").toEqual([SURFACE]);
  });

  it.each([`${HARNESS}/procedures/issue-contract.md`, `${HARNESS}/skills/engineering/dx-implement-issue/SKILL.md`])("%s links to surface-assessment.md", (file) => {
    expect(flat(file), `${file} does not name surface-assessment.md`).toContain("surface-assessment.md");
  });
});

/* A writer and a reviewer judge a code comment by one standard, so the review
   angle cannot drift from the rule the code-writing skills follow. See issues
   #653 and #622. */
describe("the code comment standard is stated once, in code-comments.md", () => {
  const STANDARD = `${HARNESS}/procedures/code-comments.md`;
  const ENGINEERING = `${HARNESS}/skills/engineering`;
  const files = runFiles([ENGINEERING]);

  const PARTS = [
    { part: "what an interface comment states", pattern: /\bunits and ranges\b/i },
    { part: "a comment that repeats the name", pattern: /\brepeats? the name\b/i },
    { part: "the derivation of a constant", pattern: /\bderivation of a constant\b/i },
    { part: "a concurrency invariant", pattern: /\bconcurrency invariant\b/i },
    { part: "a discarded alternative", pattern: /\bdiscarded alternative\b/i },
  ];

  it.each(PARTS)("only the standard states: $part", ({ pattern }) => {
    expect(files, `${STANDARD} is not a run file`).toContain(STANDARD);
    expect(holders(pattern, files), "the part has a copy outside the standard, or none in it").toEqual([STANDARD]);
  });

  it.each([
    `${ENGINEERING}/dx-code-review-quality/references/quality-angles.md`,
    `${ENGINEERING}/dx-write-implementation/SKILL.md`,
    `${ENGINEERING}/dx-write-tests/SKILL.md`,
    `${ENGINEERING}/dx-implement-issue/SKILL.md`,
    `${HARNESS}/procedures/house-style.md`,
  ])("%s links to the standard", (file) => {
    expect(flat(file), `${file} does not name code-comments.md`).toContain("code-comments.md");
  });
});
