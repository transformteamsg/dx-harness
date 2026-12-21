import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* Structural checks for capturing the surface once in a run that judges several
   dimensions. A skill run does the capture, so nothing here can exercise a live
   run. These guard the links that would silently break instead: that the run
   that sends out the dimensions runs the capture procedure, that a dispatched
   pass judges from the capture set, and that the widths are settled before any
   dimension starts. `shared-rules-once.test.ts` holds the capture mechanism
   order and the L0 floor to one copy. See issue #453. */

const HARNESS = "plugins/dx-harness";
const PROCEDURE = `${HARNESS}/procedures/capture.md`;
const ORCHESTRATOR = `${HARNESS}/skills/design/dx-design/SKILL.md`;
const PASS = `${HARNESS}/skills/design/dx-design-critique/pass.md`;
const CRITIQUE = `${HARNESS}/skills/design/dx-design-critique/critique.md`;

function read(file: string) {
  const full = path.join(process.cwd(), file);
  return fs.readFileSync(full, "utf8");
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

/* One numbered item of a markdown list, from its number to the next item at the
   same indent. */
function listItem(body: string, number: number) {
  const start = body.search(new RegExp(`^${number}\\. `, "m"));
  if (start === -1) return "";
  const rest = body.slice(start);
  const end = rest.slice(1).search(/^\d+\. /m);
  return end === -1 ? rest : rest.slice(0, end + 1);
}

const IMPROVE = "## 4. Improve what exists";

/* The one term every file uses for the files a run captured. */
const TERM = "capture set";

describe("the run that judges the dimensions captures through capture.md", () => {
  it("the orchestrator's improve mode runs it", () => {
    const improve = section(read(ORCHESTRATOR), IMPROVE);
    expect(improve.length, `${ORCHESTRATOR} has no improve section`).toBeGreaterThan(0);
    expect(improve, "improve mode does not run the capture procedure").toContain("capture.md");
  });

  it("a dispatched pass judges from the capture set", () => {
    const pass = read(PASS);
    expect(pass.length, `${PASS} is missing or empty`).toBeGreaterThan(0);
    expect(pass, `${PASS} does not point at the capture procedure`).toContain("capture.md");
    expect(pass.toLowerCase(), `${PASS} does not name the capture set`).toContain(TERM);
  });

  it("the critique's capture step records a capture set", () => {
    const capture = listItem(read(CRITIQUE), 2);
    expect(capture.length, `${CRITIQUE} has no step 2`).toBeGreaterThan(0);
    expect(capture.toLowerCase(), "critique step 2 does not name the capture set").toContain(TERM);
  });
});

/* A dimension that needs 360 extends the one capture, so the widths are
   settled before the handoff. */
describe("the capture procedure settles the widths first", () => {
  const procedure = read(PROCEDURE);

  it("settles the widths before any dimension starts", () => {
    const widths = procedure.search(/^## Step \d+: Decide the widths/m);
    const handoff = procedure.search(/^## Step \d+: Hand each dimension/m);
    expect(widths, `${PROCEDURE} has no widths step`).toBeGreaterThan(-1);
    expect(handoff, `${PROCEDURE} has no handoff step`).toBeGreaterThan(-1);
    expect(widths).toBeLessThan(handoff);
  });
});
