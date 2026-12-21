import { spawnSync } from "node:child_process";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* skill-audit.py's self-test proves the audit on fixtures. This runs it on the
   plugin's own skills, which no other test or CI step does. */

const ROOT = process.cwd();
const AUDIT = path.join(ROOT, "plugins/dx-harness/checks/skill-audit.py");

describe("the plugin's skills", () => {
  it("have no orphaned reference file and no design description over the cap", () => {
    const run = spawnSync("python3", [AUDIT], { cwd: ROOT, encoding: "utf8", timeout: 60_000 });
    const out = `${run.stdout ?? ""}${run.stderr ?? ""}`;
    expect(run.status, out).toBe(0);
    expect(out, "the audit read at least one skill").toMatch(/^OK: [1-9]\d* skills audited/m);
  });
});
