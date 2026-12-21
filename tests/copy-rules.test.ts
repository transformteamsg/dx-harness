import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* Structural checks for the copy rules after they split into the writing
   rules, which a build reads, and the review method, which stays with the copy
   pass. A skill run decides what it reads, so nothing here exercises a live
   run. These guard the properties that would silently regress instead: that a
   build never reaches the review method, that the pass still reaches the
   writing rules, and that no rule sits in both parts. See issue #460. */

const HARNESS = "plugins/dx-harness";
const RULES = `${HARNESS}/procedures/copy-rules.md`;
const COPY_SKILL = `${HARNESS}/skills/design/dx-design-copy/SKILL.md`;
const EXECUTE_DIR = `${HARNESS}/skills/design/dx-design-execute`;
const EXECUTE_IMPLEMENT = `${EXECUTE_DIR}/references/implement.md`;
const SHARED_IMPLEMENT = `${HARNESS}/procedures/implement.md`;

/* The files a build reads from entry to the end of implement. */
const BUILD_READS = [
  `${EXECUTE_DIR}/SKILL.md`,
  `${EXECUTE_DIR}/references/intent.md`,
  `${EXECUTE_DIR}/references/plan.md`,
  `${EXECUTE_DIR}/grill.md`,
  EXECUTE_IMPLEMENT,
  `${EXECUTE_DIR}/implement-craft.md`,
  SHARED_IMPLEMENT,
  `${HARNESS}/procedures/plan-approval.md`,
  `${HARNESS}/procedures/catalogue-mechanics.md`,
];

function read(file: string) {
  const full = path.join(process.cwd(), file);
  return fs.readFileSync(full, "utf8");
}

function linkLines(text: string, name: string) {
  return text.split("\n").filter((line) => line.includes(name));
}

describe("a build reaches the writing rules and not the review method", () => {
  it("sends the implement phase to the writing rules", () => {
    expect(read(EXECUTE_IMPLEMENT)).toContain("procedures/copy-rules.md");
  });

  it("names the copy skill in no file a build reads", () => {
    for (const file of BUILD_READS) {
      const text = read(file);
      expect(text, `${file} is missing`).not.toBe("");
      expect(text, file).not.toContain("dx-design-copy/SKILL.md");
      expect(text, file).not.toMatch(/copy pass skill/i);
    }
  });
});

describe("the copy review reads the writing rules", () => {
  it("tells the pass to read the writing rules", () => {
    const named = linkLines(read(COPY_SKILL), "../../../procedures/copy-rules.md");
    expect(named.length).toBeGreaterThan(0);
    expect(named.join(" ")).toMatch(/read/i);
  });
});

describe("the writing rules split cleanly from the review method", () => {
  it("puts no rule in both parts", () => {
    const skill = read(COPY_SKILL);
    expect(skill).not.toBe("");
    const ruleLines = new Set(
      read(RULES)
        .split("\n")
        .map((line) => line.trim())
        .filter((line) => line.length > 40),
    );
    expect(ruleLines.size).toBeGreaterThan(0);
    const shared = skill.split("\n").map((l) => l.trim()).filter((line) => ruleLines.has(line));
    expect(shared, `these lines are in both ${RULES} and ${COPY_SKILL}`).toEqual([]);
  });
});
