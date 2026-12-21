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
   interactive control, and the four quality grades. */
function gradingText() {
  const agent = read(AGENT);
  const before = agent.slice(0, agent.indexOf("## Output format"));
  return before
    .replace(/\*\*independently enumerate[\s\S]*?\n\n/, "")
    .replace(/\*\*4\. Design quality[\s\S]*$/, "");
}

const CODE = /\b[A-Z][A-Z0-9]*-\d+[a-z]?\b/g;

/* The agent grades no single rule. */
describe("no section of the reviewer agent grades a single rule", () => {
  it("names no rule before the output format, outside the spot-check and the quality grades", () => {
    expect(gradingText().match(CODE) ?? []).toEqual([]);
  });
});
