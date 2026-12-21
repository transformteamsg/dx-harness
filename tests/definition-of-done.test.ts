import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* Structural checks for the code-level definition of done. A skill run applies
   the procedure, so nothing here can exercise a live run against an issue.
   These guard the properties that would silently regress instead: that the
   template stays inside what a code change controls, that it points at the
   repository's own contributing guide rather than restating it, that the two
   skills consuming it reference it, and that every item names the evidence a
   reader checks it by. See issue #317. */

const HARNESS = "plugins/dx-harness";
const PROCEDURE = `${HARNESS}/procedures/definition-of-done.md`;

function read(file: string) {
  const full = path.join(process.cwd(), file);
  return fs.readFileSync(full, "utf8");
}

/* What the definition of done must not reach for. A code change cannot make any
   of these true, so an item naming one blocks an author on work they cannot do.
   Taken from the acceptance criteria of #317, as word stems. */
const OUTSIDE_A_CODE_CHANGE = [
  "deploy",
  "release",
  "environment",
  "monitor",
  "sign-off",
  "sign off",
];

/* What a restatement of the contributing guide would look like. The guide names
   the commands and holds the rule that the checks pass before a request leaves
   draft, so a second copy of either is the drift this guards against. */
const OWNED_BY_CONTRIBUTING = ["pnpm", "npm run", "yarn", "draft"];

/* The two skills #317 names as consumers. `dx-write-implementation` is not one
   of them: it hands its branch on, and the request opens through dx-create-pr,
   which applies the procedure there. */
const ROUTER = `${HARNESS}/skills/engineering/dx-implement-issue/SKILL.md`;
const PULL_REQUEST = `${HARNESS}/skills/engineering/dx-create-pr/SKILL.md`;
const CONTRACT = `${HARNESS}/procedures/issue-contract.md`;

/* A phrase from each item of the procedure, from the in-scope list in #310.
   The consumers must not restate any of them. */
const ITEMS = [
  { id: "DoD-1", text: "covered by a test or by a written manual case" },
  { id: "DoD-2", text: "boundaries, error paths and concurrent writes" },
  { id: "DoD-3", text: "the repository's own checks pass" },
  { id: "DoD-4", text: "the diff touches only what the issue names" },
  { id: "DoD-5", text: "one contract item per commit" },
  { id: "DoD-6", text: "documentation and comments the change made wrong" },
  { id: "DoD-7", text: "every new dependency has a stated reason" },
];

/* An item resting on the author's word rather than on the branch. A reviewer
   cannot check any of these by looking, so an evidence cell carrying one gives
   the item back to whoever wrote it. */
const SELF_ATTESTATION = [
  "you believe",
  "you are satisfied",
  "state that you",
  "confirm that you",
  "in your judgement",
];

/* The item rows of the procedure's table, as cells. */
function rows(procedure: string) {
  return procedure
    .split("\n")
    .filter((line) => line.startsWith("| DoD-"))
    .map((line) =>
      line
        .split("|")
        .slice(1, -1)
        .map((cell) => cell.trim()),
    );
}

/* The numbered steps of a skill file, each from its `Step N:` heading to the
   next one. A step is found by what it links or runs, not by its title. */
function steps(body: string) {
  return body.split(/\n(?=#{2,3} Step \d+:)/).filter((part) => /^#{2,3} Step \d+:/.test(part));
}

function stepHolding(body: string, needle: string) {
  return steps(body).findIndex((step) => step.includes(needle));
}

describe("the template stays inside what a code change controls", () => {
  it("names nothing outside it", () => {
    const procedure = read(PROCEDURE);
    expect(procedure.length, `${PROCEDURE} is missing or empty`).toBeGreaterThan(0);
    for (const term of OUTSIDE_A_CODE_CHANGE) {
      expect(procedure.toLowerCase(), `${PROCEDURE} names "${term}"`).not.toContain(term);
    }
  });
});

describe("a rule the contributing guide already states has one home", () => {
  it("references the guide, and restates nothing it owns", () => {
    const procedure = read(PROCEDURE);
    expect(procedure, `${PROCEDURE} is missing or empty`).toContain("CONTRIBUTING.md");
    for (const term of OWNED_BY_CONTRIBUTING) {
      expect(procedure.toLowerCase(), `${PROCEDURE} restates "${term}"`).not.toContain(term);
    }
  });
});

describe("the skills that consume the definition of done reference it", () => {
  /* The request opens through dx-create-pr in the router, and through
     `gh pr create` in dx-create-pr itself. */
  it.each([
    { consumer: ROUTER, opens: "dx-create-pr/SKILL.md" },
    { consumer: PULL_REQUEST, opens: "gh pr create" },
  ])("$consumer applies it in a step before the one that opens the request", ({ consumer, opens }) => {
    const body = read(consumer);
    const gate = stepHolding(body, "definition-of-done.md");
    const request = stepHolding(body, opens);
    expect(gate, `${consumer} has no step that links definition-of-done.md`).toBeGreaterThan(-1);
    expect(request, `${consumer} has no step that holds ${opens}`).toBeGreaterThan(-1);
    expect(gate, `${consumer} applies the definition of done after it opens the request`).toBeLessThan(request);
  });

  it("the procedure holds every phrase that stands for an item", () => {
    const procedure = read(PROCEDURE);
    for (const item of ITEMS) {
      expect(procedure, `${PROCEDURE} no longer holds "${item.text}" for ${item.id}: pick a phrase it holds`).toContain(item.text);
    }
  });

  it("neither skill restates the item list", () => {
    for (const consumer of [ROUTER, PULL_REQUEST]) {
      const body = read(consumer);
      expect(body.length, `${consumer} is missing or empty`).toBeGreaterThan(0);
      for (const item of ITEMS) {
        expect(body, `${consumer} restates "${item.text}"`).not.toContain(item.text);
      }
    }
  });
});

/* A renumbered step sequence breaks the step references silently. The router
   runs the issue contract by its step count, so both are held here. */
describe("the router and the issue contract number their steps", () => {
  it.each([ROUTER, CONTRACT])("%s numbers its steps in one unbroken sequence", (file) => {
    /* Only the count comes from the file. The expected values are generated,
       so a duplicated or skipped number fails this. */
    const numbers = [...read(file).matchAll(/^#{2,3} Step (\d+):/gm)].map((match) => Number(match[1]));
    expect(numbers.length, `${file} has no numbered steps`).toBeGreaterThan(0);
    expect(numbers, `${file} has a duplicated or skipped step number`).toEqual(numbers.map((_, index) => index + 1));
  });
});

describe("every item names the evidence a reader checks it by", () => {
  const table = rows(read(PROCEDURE));

  it("every row names evidence a reviewer can check", () => {
    expect(table.length, `${PROCEDURE} has no item rows`).toBeGreaterThan(0);
    for (const row of table) {
      expect(row.length, `${row[0]} has no row of three cells`).toBe(3);
      expect(row[2].length, `${row[0]} names no evidence`).toBeGreaterThan(0);
      for (const phrase of SELF_ATTESTATION) {
        expect(row[2].toLowerCase(), `${row[0]} rests on the author's word: "${phrase}"`).not.toContain(phrase);
      }
    }
  });
});
