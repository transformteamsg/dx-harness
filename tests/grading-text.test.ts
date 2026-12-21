import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* The reviewer agent grades a rule from the review part of its detail, which
   `scripts/rule-detail.py --for review` prints. These guard that the agent
   carries no grading text for a single rule, so a rule that is out of scope
   costs the reviewer nothing. See issue #452. */

const ROOT = process.cwd();
const HARNESS = "plugins/dx-harness";
const AGENT = `${HARNESS}/agents/dx-design-review.md`;

function read(file: string) {
  return fs.readFileSync(path.join(ROOT, file), "utf8");
}

/* The agent text a reviewer reads before the output format, less the two
   parts that name rules without grading one: the spot-check of every
   interactive control, and the design quality grades. Each part is found by
   one word of its bold label, and the test fails if either is not found, so a
   reworded label fails with a message that names it rather than a list of
   codes. */
const OUTPUT_FORMAT = "## Output format";
const SPOT_CHECK = /\*\*[^*\n]*enumerate[^*\n]*\*\*[\s\S]*?\n\n/i;
const QUALITY_GRADES = /\*\*\d+\. [^*\n]*quality[\s\S]*$/i;

const CODE = /\b[A-Z][A-Z0-9]*-\d+[a-z]?\b/g;

/* The agent grades no single rule. */
describe("no section of the reviewer agent grades a single rule", () => {
  it("names no rule before the output format, outside the spot-check and the quality grades", () => {
    const agent = read(AGENT);
    const end = agent.indexOf(OUTPUT_FORMAT);
    expect(end, `${AGENT} has no "${OUTPUT_FORMAT}" heading`).toBeGreaterThan(-1);
    const before = agent.slice(0, end);
    expect(before, `${AGENT} has no spot-check paragraph whose bold label names "enumerate"`).toMatch(SPOT_CHECK);
    expect(before, `${AGENT} has no numbered quality grade`).toMatch(QUALITY_GRADES);
    const grading = before.replace(SPOT_CHECK, "").replace(QUALITY_GRADES, "");
    expect(grading.trim().length, "the text left to check is empty").toBeGreaterThan(0);
    expect(grading.match(CODE) ?? [], "the agent grades these rules itself").toEqual([]);
  });
});
