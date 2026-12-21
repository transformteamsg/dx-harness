import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* Structural checks for the angle vocabulary of `dx-code-review`. A review run
   applies the angles, so nothing here can exercise one against a pull request;
   the eval suite grades that. These guard what drifts silently instead: a count
   of angles that goes stale when an angle is added, and an angle name in one
   file that no other file defines. See issue #621. */

const HARNESS = "plugins/dx-harness";
const ENGINEERING = `${HARNESS}/skills/engineering`;
const REVIEW = `${ENGINEERING}/dx-code-review`;
const CONTRACT = `${ENGINEERING}/dx-code-review-contract`;

/* The orchestrator and each of its facets: every directory whose files a
   review run reads. */
const REVIEW_DIRS = fs
  .readdirSync(path.join(process.cwd(), ENGINEERING))
  .filter((name) => name === "dx-code-review" || name.startsWith("dx-code-review-"))
  .map((name) => `${ENGINEERING}/${name}`);

/* SKILL.md and every file under references/ in each review directory. */
function reviewFiles() {
  return REVIEW_DIRS.flatMap((dir) => {
    const references = path.join(process.cwd(), dir, "references");
    const files = fs.existsSync(references)
      ? fs.readdirSync(references).map((name) => `${dir}/references/${name}`)
      : [];
    return [`${dir}/SKILL.md`, ...files];
  });
}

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

/* Each facet's `*-angle.md` or `*-angles.md` reference file defines its angles,
   one `###` heading each. */
function angles() {
  const names = reviewFiles()
    .filter((file) => /-angles?\.md$/.test(file))
    .flatMap((file) => [...read(file).matchAll(/^### (.+)$/gm)].map((match) => match[1].trim()));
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
  const files = reviewFiles();

  it("no file states a count of angles", () => {
    expect(files.length).toBeGreaterThan(1);
    for (const file of files) {
      const body = read(file);
      for (const pattern of ANGLE_COUNTS) {
        expect(body, `${file} counts the angles`).not.toMatch(pattern);
      }
    }
  });

  it("the orchestrator's facet list names every angle a facet defines", () => {
    const list = section(read(`${REVIEW}/SKILL.md`), "## Facets");
    expect(list).not.toBe("");
    for (const angle of angles()) {
      expect(list, `SKILL.md does not name ${angle}`).toContain(angle);
    }
  });

  it("the registry's Angle rule names every angle a facet defines", () => {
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

/* Where the overlay and the standard carry the same ID, the overlay's row
   wins, so an ID that names two patterns hides the shipped one in this
   repository. See issue #622. */
describe("a shipped pattern ID names the same pattern in this repository's overlay", () => {
  function names(file: string) {
    const rows = read(file)
      .split("\n")
      .filter((line) => line.startsWith("| AP-"))
      .map((line) => line.split("|").map((cell) => cell.trim()));
    expect(rows.length, `${file} has no pattern rows`).toBeGreaterThan(0);
    return new Map(rows.map((cells) => [cells[1], cells[3].toLowerCase()]));
  }

  it("every ID in both files carries one pattern name", () => {
    const overlay = names("review/agent-patterns.md");
    const shared = [...names(`${REVIEW}/references/agent-pattern-standard.md`)].filter(([id]) => overlay.has(id));
    expect(shared.length, "the overlay shares no ID with the standard").toBeGreaterThan(0);
    for (const [id, name] of shared) {
      expect(overlay.get(id), `${id} names two patterns`).toBe(name);
    }
  });
});

/* A test that asserts only on a mock, a snapshot, or nothing does not exercise
   a contract scenario. Test quality defines that, and the issue and test plan
   check runs before any angle, so it must link to the definition rather than
   carry a second copy that can disagree. */
describe("the issue and test plan check takes what counts as a test from Test quality", () => {
  it("a facet defines the angle the check links to", () => {
    expect(angles()).toContain("Test quality");
  });

  it("the check names Test quality", () => {
    expect(read(`${CONTRACT}/references/issue-and-test-plan-check.md`)).toContain("Test quality");
  });
});

/* A `CI coverage` section in REVIEW.md names a checklist item by its bold
   label alone, so a label that two angles share would let one declaration
   skip both items. See issue #633. */
describe("each checklist item has a name no other item has", () => {
  it("no bold item label appears in two angle references, or twice in one", () => {
    const labels = reviewFiles()
      .filter((file) => /-angles?\.md$/.test(file))
      .flatMap((file) => [...read(file).matchAll(/^- \*\*(.+?):\*\*/gm)].map((match) => match[1].toLowerCase()));
    expect(labels.length, "no checklist item was found").toBeGreaterThan(0);
    const repeated = labels.filter((label, i) => labels.indexOf(label) !== i);
    expect(repeated, `item names used twice: ${repeated.join(", ")}`).toEqual([]);
  });
});
