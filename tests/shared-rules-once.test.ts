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
const VALIDATE = path.join(ROOT, HARNESS, "checks/design-catalog-validate.py");
const CHECKS_README = `${HARNESS}/checks/README.md`;

/* A missing file throws, so a negative assertion cannot pass on it. */
function read(file: string) {
  return fs.readFileSync(path.join(ROOT, file), "utf8");
}

function flat(file: string) {
  return read(file).replace(/\s+/g, " ");
}

/* Every markdown file a design run can read: the design skills, the reviewer
   agent, and the shared procedures. Evals are test data, not run text. */
function runFiles(): string[] {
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
  for (const dir of [DESIGN, `${HARNESS}/agents`, `${HARNESS}/procedures`]) walk(dir);
  return out.sort();
}

/* The run files whose flattened text matches a pattern. */
function holders(pattern: RegExp) {
  return runFiles().filter((file) => pattern.test(flat(file)));
}

/* The run files that name every id in a set. */
function namingAll(ids: string[]) {
  return runFiles().filter((file) => {
    const text = read(file);
    return ids.every((id) => new RegExp(`\\b${id}\\b`).test(text));
  });
}

/* One bullet of a markdown list, from its bold label to the next bold label. */
function bullet(file: string, label: string, next: string) {
  const text = flat(file);
  const start = text.indexOf(`**${label}**`);
  if (start === -1) return "";
  const end = text.indexOf(`**${next}**`, start);
  return end === -1 ? text.slice(start) : text.slice(start, end);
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

/* A field list that each copy of the return-to-caller payload carried. */
const PAYLOAD = [
  { name: "the build input", pattern: /granted waivers and the L1 approver/i },
  { name: "the review bundle", pattern: /the waivers applied/i },
  { name: "the pass input", pattern: /capture set,? and (its|this pass's|that pass's) subset/i },
  { name: "the pass handoff", pattern: /the mode token, the accepted findings, and the design.ticket reference/i },
];

describe("the rule sets the tests compare against", () => {
  it("come from the rule list and redirects.yaml", () => {
    expect(LIST.status, LIST.stderr).toBe(0);
    expect(L0.length, "the rule list has no L0 rule").toBeGreaterThan(0);
    expect(LAY.length, "redirects.yaml maps no LAY control to a LAY rule").toBeGreaterThan(0);
  });
});

/* Contract item 1: each rule has its text in one file, and every other file
   that needs it names that file. */
describe("1. one copy of each rule", () => {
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

  /* verify.md held two capture lines the critique did not. They move, so the
     one copy loses nothing. */
  it("the critique keeps the capture lines that only verify had", () => {
    const critique = flat(CRITIQUE);
    expect(critique, "the critique lost the agent-browser fallback").toMatch(/os error 35/);
    expect(critique, "the critique lost the any-source rule").toMatch(/any source is fine/i);
  });

  it("the async evidence gate (EVD-1) is only in the design review procedure", () => {
    expect(holders(/the success state,? and the error state/i), "EVD-1 has more than one copy").toEqual([REVIEW]);
  });

  it("verify points at the design review procedure for EVD-1", () => {
    expect(flat(VERIFY), `${VERIFY} does not send EVD-1 to design-review.md`).toMatch(
      /EVD-1[^.]*design-review\.md|design-review\.md[^.]*EVD-1/,
    );
  });

  /* verify.md's copy held the N/A outcome. It moves, so the one copy loses
     nothing. */
  it("the design review procedure keeps the N/A outcome that only verify had", () => {
    expect(flat(REVIEW), "design-review.md lost the N/A outcome").toMatch(/state does not exist/);
  });

  it.each(PAYLOAD)("$name is only in the return-to-caller contract", ({ pattern }) => {
    expect(read(CONTRACT).length, `${CONTRACT} is missing or empty`).toBeGreaterThan(0);
    expect(holders(pattern), "the payload has more than one copy").toEqual([CONTRACT]);
  });

  it.each([EXECUTE, ORCHESTRATOR, PASS, CAPTURE])("%s names the return-to-caller contract", (file) => {
    expect(flat(file), `${file} does not name return-to-caller.md`).toContain("return-to-caller.md");
  });
});

/* Contract item 2: a skill gets the L0 floor from the catalogue by tier, and
   the skill text names no L0 rule. A file that names one L0 rule for its own
   reason, such as the flow pass naming CMP-2, is not a copy of the floor. */
describe("2. a skill reads the L0 floor from the catalogue", () => {
  const floor = bullet(MECHANICS, "L0", "L1");

  it("the catalogue mechanics put every L0 rule on every list", () => {
    expect(flat(MECHANICS)).toMatch(/every L0 rule is on every list/i);
  });

  /* pass.md held the one rule about the floor that the catalogue does not:
     a pass records an L0 failure outside its dimension. It moves here. */
  it("the mechanics bind the floor whatever the dimension", () => {
    expect(floor.length, `${MECHANICS} has no L0 bullet`).toBeGreaterThan(0);
    expect(floor, "the L0 bullet does not bind every dimension").toMatch(/dimension/i);
    expect(floor, "the L0 bullet does not forbid a silent drop").toMatch(/record/i);
  });

  /* execute's block bound the floor before the run had its list. */
  it("the mechanics bind the floor before the run has its list", () => {
    expect(floor, "the L0 bullet does not bind before the list").toMatch(/before/i);
  });

  it.each([EXECUTE, PASS, IMPLEMENT])("%s names no L0 rule in a floor statement", (file) => {
    const text = flat(file);
    expect(text.length, `${file} is missing or empty`).toBeGreaterThan(0);
    expect(text, `${file} still carries an L0 block`).not.toMatch(/Non-negotiables|L0 is never scoped out/);
    const named = L0.filter((id) => new RegExp(`\\b${id}\\b`).test(read(file)));
    if (file !== EXECUTE) expect(named, `${file} names L0 rules`).toEqual([]);
  });

  it.each([EXECUTE, PASS])("%s takes the floor from the catalogue mechanics", (file) => {
    expect(flat(file), `${file} does not name the catalogue mechanics`).toContain("catalogue-mechanics.md");
  });

  it("the capture procedure takes the floor from the mechanics, not from pass.md", () => {
    expect(flat(CAPTURE), "capture.md still sends the floor to pass.md").not.toMatch(/L0 section of `pass\.md`/);
    expect(flat(CAPTURE), "capture.md does not name the mechanics").toContain("catalogue-mechanics.md");
  });
});

/* Contract item 3: a payload field a skill needs goes into the contract. */
describe("3. a skill that needs a new payload field adds it to the contract", () => {
  const contract = flat(CONTRACT);

  it("the contract says a new field goes into it", () => {
    expect(contract.length, `${CONTRACT} is missing or empty`).toBeGreaterThan(0);
    expect(contract, "the contract does not own new fields").toMatch(/field[^.]*(add|goes)[^.]*(here|this (file|contract))/i);
  });

  /* The review bundle that execute returned had seven parts. Each one is in
     the contract, so no caller depends on execute's own text. */
  it.each([
    "built changes", "sprint contract", "approved plan", "component inventory",
    "judgment and hybrid", "waivers applied", "evidence captured",
  ])("the contract's review bundle carries %s", (part) => {
    expect(contract, `the review bundle lost ${part}`).toContain(part);
  });

  it.each([EXECUTE, ORCHESTRATOR, PASS])("%s defines no payload field of its own", (file) => {
    const text = flat(file);
    expect(text.length, `${file} is missing or empty`).toBeGreaterThan(0);
    for (const { name, pattern } of PAYLOAD) expect(text, `${file} lists ${name}`).not.toMatch(pattern);
    expect(text, `${file} lists the review bundle`).not.toMatch(/component inventory, the in-scope judgment/i);
  });

  /* Five references point at execute's "Two ways in" and at pass.md's two
     entries. They must still land on a section that exists. */
  it("execute keeps the section its own references name", () => {
    expect(read(EXECUTE)).toMatch(/^## Two ways in/m);
  });

  it("pass.md keeps the two entries the pass skills name", () => {
    expect(read(PASS)).toMatch(/^## Two entries/m);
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

  it.each(PASSES)("%s names pass.md once", (file) => {
    expect(read(file).match(/pass\.md/g) ?? [], `${file} does not name pass.md exactly once`).toHaveLength(1);
  });
});

/* Also true when done: the validator passes, and each dx-sync check whose
   copies are gone goes with them. The validator run itself is in
   grading-text.test.ts. */
describe("4. the sync checks for the removed copies are gone", () => {
  const validator = fs.readFileSync(VALIDATE, "utf8");

  it.each(["L0-SYNC", "LAY-SYNC"])("the validator has no %s check", (tag) => {
    expect(validator, `the validator still runs [${tag}]`).not.toContain(`[${tag}]`);
  });

  it.each(["L0-SYNC", "LAY-SYNC"])("checks/README.md documents no %s check", (tag) => {
    expect(read(CHECKS_README), `the README still documents [${tag}]`).not.toContain(`[${tag}]`);
  });

  it("no run file carries a dx-sync fence for the removed copies", () => {
    expect(holders(/dx-sync:(L0|lay-controls)\b/), "a fence is left behind").toEqual([]);
  });

  it("the validator passes", () => {
    const run = spawnSync("python3", [VALIDATE], { cwd: ROOT, encoding: "utf8" });
    expect(run.status, `${run.stdout}${run.stderr}`).toBe(0);
  });
});

/* The pattern pass judges the line measure under LAY-4 and TYP-6, which state
   different numbers. The skill states one range, so a run never picks between
   two. See issue #503. */
describe("the pattern skill states one line-length measure", () => {
  it("states neither the 40–60 target nor the 80ch ceiling", () => {
    const text = flat(PATTERN);
    expect(text, "the skill keeps the 40–60 target").not.toMatch(/40\s*[–-]\s*60/);
    expect(text, "the skill keeps LAY-4's 80ch ceiling").not.toMatch(/\b80\s*ch\b/);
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
