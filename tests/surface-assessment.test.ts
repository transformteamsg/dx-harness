import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* Structural checks for the surface assessment: whether an issue's work touches
   the frontend, the backend, both, or neither. A skill run makes the assessment,
   so nothing here can exercise a live run against an issue. These guard the
   properties that would silently regress instead: that the vocabulary has one
   home, and that the issue contract runs it. shared-rules-once.test.ts holds
   the derivation rule to one copy. See issue #318. */

const HARNESS = "plugins/dx-harness";
const PROCEDURE = `${HARNESS}/procedures/surface-assessment.md`;
const CONTRACT = `${HARNESS}/procedures/issue-contract.md`;

function read(file: string) {
  const full = path.join(process.cwd(), file);
  return fs.readFileSync(full, "utf8");
}

/* The closed set of values an assessment can take. `neither` is in the set
   because a change to tooling, to a shared procedure, or to documentation
   touches no product surface, and a vocabulary of three would force that work
   into a bucket it does not belong in. */
const VALUES = ["frontend", "backend", "both", "neither"];

/* The numbered steps of a procedure or skill, as integers. */
function steps(body: string) {
  return [...body.matchAll(/^#{2,3} Step (\d+):/gm)].map((match) => Number(match[1]));
}

describe("the assessment has a value and a home", () => {
  const procedure = read(PROCEDURE);

  it("names the closed set of values", () => {
    expect(procedure.length, `${PROCEDURE} is missing or empty`).toBeGreaterThan(0);
    for (const value of VALUES) {
      expect(procedure, `${PROCEDURE} does not name \`${value}\``).toContain(`\`${value}\``);
    }
  });

  it("the issue contract runs it", () => {
    const contract = read(CONTRACT);
    expect(contract.length, `${CONTRACT} is missing or empty`).toBeGreaterThan(0);
    expect(contract, `${CONTRACT} does not run the procedure`).toContain(
      "surface-assessment.md",
    );
  });
});

describe("the issue contract", () => {
  const contract = read(CONTRACT);

  it("numbers its steps in one unbroken sequence", () => {
    /* Only the count comes from the file. The expected values are generated, so
       a duplicated or skipped number fails this. Inserting the assessment
       renumbers every step after it. */
    const numbers = steps(contract);
    expect(numbers.length, `${CONTRACT} has no numbered steps`).toBeGreaterThan(0);
    expect(numbers).toEqual(numbers.map((_, index) => index + 1));
  });
});
