import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { parse } from "yaml";

/* CI runs the plugin's checks: the Vitest tests, every check script's
   --self-test, and design-catalog-validate.py. The gate runs from `pnpm check`, and the
   self-tests run with the rest of the tests. See issues #224 and #401. */

function readRoot(file: string) {
  return fs.readFileSync(path.join(process.cwd(), file), "utf8");
}

const scripts: Record<string, string> = JSON.parse(readRoot("package.json")).scripts;

describe("pnpm check", () => {
  it("runs design-catalog-validate.py", () => {
    expect(scripts.check, "pnpm check does not run design-catalog-validate.py").toMatch(/^python3 plugins\/dx-harness\/checks\/design-catalog-validate\.py\b/);
  });
});

type Step = { name?: string; run?: string; "continue-on-error"?: unknown };
type Job = { steps?: Step[]; "continue-on-error"?: unknown };

/* The step is found by the command it runs, not by its name. */
describe(".github/workflows/ci.yml", () => {
  const jobs = Object.values((parse(readRoot(".github/workflows/ci.yml")) as { jobs?: Record<string, Job> }).jobs ?? {});
  const job = jobs.find((j) => j.steps?.some((step) => step.run?.trim() === "pnpm check"));
  const step = job?.steps?.find((s) => s.run?.trim() === "pnpm check");

  it("runs pnpm check as its own step", () => {
    expect(step, "no CI step runs pnpm check").toBeDefined();
  });

  it("lets a failing check fail the job", () => {
    expect(step?.["continue-on-error"], "the pnpm check step sets continue-on-error").toBeUndefined();
    expect(job?.["continue-on-error"], "the job that runs pnpm check sets continue-on-error").toBeUndefined();
  });
});

/* Every check script that carries a self-test, found on disk rather than
   listed here, so a new check's self-test cannot be left out of the run. */
const CHECKS = "plugins/dx-harness/checks";
const SELF_TESTS = fs
  .readdirSync(path.join(process.cwd(), CHECKS))
  .filter((file) => file.endsWith(".py"))
  .filter((file) => /["']--self-test["']/.test(readRoot(path.join(CHECKS, file))))
  .map((file) => `python3 ${CHECKS}/${file} --self-test`);

describe("the check scripts' self-tests", () => {
  it("are found on disk", () => {
    expect(SELF_TESTS.length, `no check script in ${CHECKS} has a self-test`).toBeGreaterThan(0);
  });

  it("all run from test:checks, which pnpm test calls after vitest", () => {
    const steps = scripts.test?.split(" && ") ?? [];
    expect(steps, "pnpm test does not run test:root").toContain("pnpm run test:root");
    expect(steps, "pnpm test does not run test:checks").toContain("pnpm run test:checks");
    expect(steps.indexOf("pnpm run test:root"), "pnpm test runs test:checks before vitest").toBeLessThan(steps.indexOf("pnpm run test:checks"));
    const listed = scripts["test:checks"]?.split(" && ") ?? [];
    const missing = SELF_TESTS.filter((command) => !listed.includes(command));
    expect(missing, `test:checks leaves out: ${missing.join(", ")}`).toEqual([]);
  });

  it("do not run from pnpm check or any check:* script", () => {
    const gateScripts = Object.entries(scripts).filter(([name]) => name === "check" || name.startsWith("check:"));
    expect(gateScripts.filter(([, command]) => command.includes("--self-test"))).toEqual([]);
  });

  it("run in CI after Python and PyYAML are set up", () => {
    const ci = readRoot(".github/workflows/ci.yml");
    const test = ci.indexOf("run: pnpm run test:checks\n");
    expect(test).toBeGreaterThan(-1);
    for (const setup of ["uses: actions/setup-python", "run: pip install pyyaml"]) {
      expect(ci.indexOf(setup)).toBeGreaterThan(-1);
      expect(ci.indexOf(setup)).toBeLessThan(test);
    }
  });
});
