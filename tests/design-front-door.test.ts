import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* The dx-design front door paces its interview by the vendored grilling
   procedure, so its grill step links grilling.md rather than stating a pacing
   rule of its own. `shared-rules-once.test.ts` holds the return-to-caller
   mechanics to one copy. See issue #499. */

const HARNESS = "plugins/dx-harness";
const FRONT_DOOR = `${HARNESS}/skills/design/dx-design`;
const ORCHESTRATOR = `${FRONT_DOOR}/SKILL.md`;

/* A missing file throws, so a negative assertion cannot pass on it. */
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

describe("the grill step paces by grilling.md", () => {
  const grill = section(read(ORCHESTRATOR), "## 2. Grill first").replace(/\s+/g, " ");

  it("the orchestrator's grill names the grilling procedure", () => {
    expect(grill.length, `${ORCHESTRATOR} has no grill section`).toBeGreaterThan(0);
    expect(grill, "the grill does not name grilling.md").toContain("grilling.md");
  });
});
