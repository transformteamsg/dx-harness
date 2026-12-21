import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* The generator writes `.dx/design.json` from a product's DESIGN.md. An
   override names a rule that a design run lists: a base rule, or a placeholder
   control in catalog.yaml. An old catalogue code that base rules replace is
   rejected, and the error names the codes to use. See issue #537. */

const ROOT = process.cwd();
const HARNESS = path.join(ROOT, "plugins/dx-harness");

/* The generator reads the catalogue and the rules from the plugin it sits in,
   and takes no flag for another path. So the fixture is a plugin tree of its
   own: the generator, the checklib it loads, and a catalogue with one base
   rule, one placeholder control, and one old code that two base rules
   replace. */
function fixturePlugin() {
  const plugin = fs.mkdtempSync(path.join(os.tmpdir(), "generate-design-json-plugin-"));
  const put = (file: string, text: string) => {
    fs.mkdirSync(path.dirname(path.join(plugin, file)), { recursive: true });
    fs.writeFileSync(path.join(plugin, file), text);
  };
  put("scripts/generate-design-json.py", fs.readFileSync(path.join(HARNESS, "scripts/generate-design-json.py"), "utf8"));
  put("checks/checklib.py", fs.readFileSync(path.join(HARNESS, "checks/checklib.py"), "utf8"));
  put("standards/catalog.yaml", [
    "meta:",
    "  version: \"1.0.0\"",
    "controls:",
    "  - id: TST-2",
    "    tier: L1",
    "  - id: TST-9",
    "    tier: L2",
    "",
  ].join("\n"));
  for (const code of ["TST-1a", "TST-1b"]) {
    put(`standards/rules/tst/${code}.md`, `---\ncode: ${code}\ntier: L2\ncheck: lint\n---\n\n# ${code}: A fixture rule\n`);
  }
  put("standards/rules/redirects.yaml", "codes:\n  TST-9: [TST-1a, TST-1b]\n");
  return plugin;
}

const PLUGIN = fixturePlugin();
const SCRIPT = path.join(PLUGIN, "scripts/generate-design-json.py");

function generate(overrides: string) {
  const repo = fs.mkdtempSync(path.join(os.tmpdir(), "generate-design-json-"));
  fs.writeFileSync(path.join(repo, "DESIGN.md"), `# DESIGN.md\n\n## Overrides\n${overrides}\n`);
  const run = spawnSync("python3", [SCRIPT, repo], { cwd: ROOT, encoding: "utf8" });
  const out = path.join(repo, ".dx", "design.json");
  return {
    status: run.status,
    out: `${run.stdout ?? ""}${run.stderr ?? ""}`,
    json: fs.existsSync(out) ? (JSON.parse(fs.readFileSync(out, "utf8")) as { overrides?: { control: string }[] }) : null,
  };
}

describe("a standing override in DESIGN.md", () => {
  it("names a base rule, and the projection carries it", () => {
    const run = generate("- TST-1a (L2): title case in the product name - reason: brand lockup");
    expect(run.status, run.out).toBe(0);
    expect(run.json?.overrides?.map((o) => o.control)).toEqual(["TST-1a"]);
  });

  it("names a placeholder control, and the projection carries it", () => {
    const run = generate("- TST-2 (L1): print sheet spacing - reason: no token layer; approver: J. Tan");
    expect(run.status, run.out).toBe(0);
    expect(run.json?.overrides?.map((o) => o.control)).toEqual(["TST-2"]);
  });

  it("names an old catalogue code, and the run stops with the new codes", () => {
    const run = generate("- TST-9 (L2): title case - reason: brand lockup");
    expect(run.status, run.out).toBe(3);
    expect(run.out).toMatch(/TST-9 is an old catalogue code/);
    expect(run.out).toContain("TST-1a, TST-1b");
    expect(run.json, "the projection was written").toBeNull();
  });
});
