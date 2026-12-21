import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { beforeAll, describe, expect, it } from "vitest";

/* The checks get the rules that apply from the resolution in checklib.py, the
   one the list command uses, so a design skill and a check agree on which
   rules apply. The checklib self-test holds each door to resolve_rules, and
   the cases below run each check. See issue #479. */

const ROOT = process.cwd();
const CHECKS = path.join(ROOT, "plugins/dx-harness/checks");

/* An unreadable catalogue stops the check. Each check runs
   from a copy of checks/ with no standards/ beside it, so the catalogue
   cannot be read. */
describe("a check whose catalogue cannot be read", () => {
  let work = "";
  let checks = "";

  beforeAll(() => {
    work = fs.mkdtempSync(path.join(os.tmpdir(), "check-rule-resolution-"));
    checks = path.join(work, "checks");
    fs.cpSync(CHECKS, checks, { recursive: true });
    fs.writeFileSync(path.join(work, "page.tsx"), "export const Page = () => <p>Hello</p>;\n");
    fs.mkdirSync(path.join(work, "docs", "decisions"), { recursive: true });
    fs.writeFileSync(path.join(work, "docs", "decisions", "0001-page.md"),
      "# 0001 page\n\n## Controls in scope\n\nA11Y-2, TOK-1.\n\n## Verify verdict\n\n" +
      "| Control | Method | Evidence |\n| --- | --- | --- |\n| A11Y-2 | unverified | |\n");
  });

  function run(file: string, ...args: string[]) {
    const env = { ...process.env, PATH: `${path.join(ROOT, "node_modules/.bin")}${path.delimiter}${process.env.PATH}` };
    const result = spawnSync("python3", [path.join(checks, file), ...args.map((a) => a.replace("<work>", work))],
      { cwd: work, encoding: "utf8", env, timeout: 60_000 });
    return { status: result.status, out: `${result.stdout ?? ""}${result.stderr ?? ""}` };
  }

  const cases: [string, string[]][] = [
    ["audit-record.py", ["--repo-root", "<work>", "<work>/docs/decisions/0001-page.md"]],
    ["detect.py", ["<work>/page.tsx"]],
    ["reaudit-scope.py", ["--repo-root", "<work>", "A11Y-2"]],
    ["rendered-check.py", []],
    ["type-scan.py", ["<work>/page.tsx"]],
    ["waiver-reconcile.py", ["--repo-root", "<work>", "--src", "<work>/page.tsx"]],
  ];

  it.each(cases)("%s says it could not resolve the rules", (file, args) => {
    const result = run(file, ...args);
    expect(result.out).toMatch(/ERROR [\w-]+: could not resolve the rules that apply/);
  });

  it.each(cases)("%s never guesses a tier and reports nothing as passed", (file, args) => {
    const result = run(file, ...args);
    expect(result.status, result.out).not.toBe(0);
    expect(result.out, "fell back to an embedded copy").not.toMatch(/embedded|fallback/i);
    expect(result.out, "crashed instead of saying why").not.toMatch(/Traceback/);
    expect(result.out, "reported a pass").not.toMatch(/^OK\b|passed/m);
  });
});
