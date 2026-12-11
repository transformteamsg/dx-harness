import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* Structural checks for the angle vocabulary of `dx-code-review`. A review run
   applies the angles, so nothing here can exercise one against a pull request;
   the eval suite grades that. These guard what drifts silently instead: a count
   of angles that goes stale when an angle is added, and an angle name in one
   file that no other file defines. See issue #621. */

const HARNESS = "plugins/dx-harness";
const REVIEW = `${HARNESS}/skills/engineering/dx-code-review`;

function read(file: string) {
  return fs.readFileSync(path.join(process.cwd(), file), "utf8");
}

/* One section of a markdown file, from its heading to the next heading at the
   same level. */
function section(body: string, heading: string) {
  const start = body.indexOf(heading);
  if (start === -1) return "";
  const rest = body.slice(start + heading.length);
  const level = heading.slice(0, heading.indexOf(" ")).length;
  const end = rest.indexOf(`\n${"#".repeat(level)} `);
  return end === -1 ? rest : rest.slice(0, end);
}

/* review-angles.md is the one file that defines an angle, one `###` heading each. */
function angles() {
  const names = [...read(`${REVIEW}/references/review-angles.md`).matchAll(/^### (.+)$/gm)].map(
    (match) => match[1].trim(),
  );
  expect(names.length).toBeGreaterThan(0);
  return names;
}

const COUNT = "(?:\\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)";

/* "8 angles", "8 review angles", "Run all eight", and a list introduced as
   "Eight, run by ..." are the forms a stale count has taken in these files. */
const ANGLE_COUNTS = [
  new RegExp(`\\b${COUNT}(?:\\s+review)?\\s+angles\\b`, "i"),
  new RegExp(`\\bRun all ${COUNT}\\.`, "i"),
  new RegExp(`^${COUNT}, run by`, "im"),
];

describe("the review files name the angles rather than count them", () => {
  const files = fs
    .readdirSync(path.join(process.cwd(), `${REVIEW}/references`))
    .map((name) => `${REVIEW}/references/${name}`)
    .concat(`${REVIEW}/SKILL.md`);

  it("no file states a count of angles", () => {
    expect(files.length).toBeGreaterThan(1);
    for (const file of files) {
      const body = read(file);
      for (const pattern of ANGLE_COUNTS) {
        expect(body, `${file} counts the angles`).not.toMatch(pattern);
      }
    }
  });

  it("SKILL.md names every angle that review-angles.md defines", () => {
    const list = section(read(`${REVIEW}/SKILL.md`), "## Review angles");
    expect(list).not.toBe("");
    for (const angle of angles()) {
      expect(list, `SKILL.md does not name ${angle}`).toContain(angle);
    }
  });

  it("the registry's Angle rule names every angle that review-angles.md defines", () => {
    const rule =
      read(`${REVIEW}/references/agent-pattern-registry.md`)
        .split("\n")
        .find((line) => line.startsWith("- **Angle**")) ?? "";
    expect(rule).not.toBe("");
    for (const angle of angles()) {
      expect(rule, `the Angle rule does not name ${angle}`).toContain(angle);
    }
  });
});

/* The Angle column of a pattern table, one value per `AP-NNN` row. */
function patternAngles(file: string) {
  const values = read(file)
    .split("\n")
    .filter((line) => line.startsWith("| AP-"))
    .map((line) => line.split("|")[2].trim());
  expect(values.length, `${file} has no pattern rows`).toBeGreaterThan(0);
  return values;
}

describe("every agent pattern names an angle that exists", () => {
  it.each([`${REVIEW}/references/agent-pattern-standard.md`, "review/agent-patterns.md"])(
    "%s",
    (file) => {
      const known = angles();
      for (const angle of patternAngles(file)) {
        expect(known, `${file} names the angle "${angle}"`).toContain(angle);
      }
    },
  );
});

/* A test that asserts only on a mock, a snapshot, or nothing does not exercise
   a contract scenario. Test quality defines that, and the issue and test plan
   check runs before any angle, so it must link to the definition rather than
   carry a second copy that can disagree. */
describe("the issue and test plan check takes what counts as a test from Test quality", () => {
  it("review-angles.md defines the angle the check links to", () => {
    expect(angles()).toContain("Test quality");
  });

  it("the check names Test quality", () => {
    expect(read(`${REVIEW}/references/issue-and-test-plan-check.md`)).toContain("Test quality");
  });
});

describe("the eval suite covers the failure modes of AI-generated code", () => {
  const suite = JSON.parse(read(`${REVIEW}/evals/evals.json`));
  const names: string[] = suite.evals.map((evalCase: { name: string }) => evalCase.name);

  it.each([
    ["a contract mismatch", "contract-mismatch-is-important"],
    ["invented behaviour", "invented-behaviour-severity"],
    ["a mock-only test", "mock-only-test-counts-as-missing"],
  ])("has a case for %s", (_, name) => {
    expect(names).toContain(name);
  });
});
