import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { parse } from "yaml";

/* The list command prints the rules in scope for a product and a run, so a
   design skill reads a slice of the rules instead of all of them. The rules are
   the base rules in standards/rules/, plus the placeholder controls that stay in
   catalog.yaml. ADR-0003 sets how a run selects them. These run the command
   against throwaway product repositories. See issues #457 and #537. */

const ROOT = process.cwd();
const SCRIPT = path.join(ROOT, "plugins/dx-harness/scripts/in-scope-rules.py");
const RULES = path.join(ROOT, "plugins/dx-harness/standards/rules");

interface Product {
  designMd?: string;
  config?: unknown;
}

/* A product repository with an optional DESIGN.md and design-lint.config.json. */
function product({ designMd, config }: Product = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "in-scope-rules-"));
  if (designMd !== undefined) fs.writeFileSync(path.join(dir, "DESIGN.md"), designMd);
  if (config !== undefined) fs.writeFileSync(path.join(dir, "design-lint.config.json"), JSON.stringify(config));
  return dir;
}

function list(repo: string, ...args: string[]) {
  const run = spawnSync("python3", [SCRIPT, repo, ...args], { cwd: ROOT, encoding: "utf8" });
  return { status: run.status, out: `${run.stdout ?? ""}${run.stderr ?? ""}`, stdout: run.stdout ?? "" };
}

/* The rule codes the list prints, one rule to a row. */
function ruleIds(stdout: string) {
  return [...stdout.matchAll(/^- ([A-Z][A-Z0-9]*-\d+[a-z]?) /gm)].map((m) => m[1]);
}

/* The expected side comes from the rule files and redirects.yaml, read here with
   the yaml package, so it does not come from the code under test. */
const redirects = parse(fs.readFileSync(path.join(RULES, "redirects.yaml"), "utf8")) as {
  codes: Record<string, string[]>;
};

function ruleFiles() {
  return fs
    .readdirSync(RULES, { recursive: true, encoding: "utf8" })
    .filter((file) => file.endsWith(".md") && !/(README|MAPPING)\.md$/.test(file))
    .map((file) => {
      const match = /^---\n([\s\S]*?)\n---\n/.exec(fs.readFileSync(path.join(RULES, file), "utf8"));
      return (match ? parse(match[1]) : {}) as { code: string; tier: string };
    });
}

/* The judged rules in the MAPPING.md tables, with the tier each one takes. */
function judgedRules() {
  return fs
    .readdirSync(RULES, { recursive: true, encoding: "utf8" })
    .filter((file) => file.endsWith("MAPPING.md"))
    .flatMap((file) => fs.readFileSync(path.join(RULES, file), "utf8").split("\n"))
    .map((line) => line.split("|").map((cell) => cell.trim()))
    .filter((cells) => cells[3] === "judged")
    .map((cells) => ({ code: /([A-Z][A-Z0-9]*-\d+[a-z])/.exec(cells[2])?.[1] ?? "", tier: cells[cells.length - 2] }));
}

const LINT = ruleFiles().map((rule) => rule.code);
const JUDGED = judgedRules().map((rule) => rule.code);
const L0 = [
  ...ruleFiles().filter((rule) => rule.tier === "L0").map((rule) => rule.code),
  ...judgedRules().filter((rule) => rule.tier === "L0").map((rule) => rule.code),
];

/* The controls that stay in catalog.yaml because no base rule replaces them. A
   control scoped to some products or audiences is left out, because a product
   with no DESIGN.md names neither. */
const catalog = parse(fs.readFileSync(path.join(ROOT, "plugins/dx-harness/standards/catalog.yaml"), "utf8")) as {
  controls: { id: string; products?: string[]; audiences?: string[] }[];
};
const PLACEHOLDERS = catalog.controls
  .filter((control) => !(control.id in redirects.codes) && !control.products && !control.audiences)
  .map((control) => control.id);

/* Contract item 1: a run gets base rules. */
describe("a run on a product with no DESIGN.md", () => {
  const run = list(product());

  it("lists base rules, judged and lint", () => {
    expect(run.status, run.out).toBe(0);
    const ids = ruleIds(run.stdout);
    expect(LINT.length, "the rule files hold no rule").toBeGreaterThan(0);
    expect(JUDGED.length, "the MAPPING.md tables hold no judged rule").toBeGreaterThan(0);
    expect(LINT.filter((code) => !ids.includes(code)), "these lint rules are missing").toEqual([]);
    expect(JUDGED.filter((code) => !ids.includes(code)), "these judged rules are missing").toEqual([]);
  });

  it("lists no catalogue control that a base rule replaces", () => {
    expect(run.status, run.out).toBe(0);
    const ids = ruleIds(run.stdout);
    expect(ids.length, "the list is empty").toBeGreaterThan(0);
    const replaced = ids.filter((id) => id in redirects.codes);
    expect(replaced, "these old codes are still on the list").toEqual([]);
  });

  it("names the selection it came from", () => {
    expect(run.status, run.out).toBe(0);
    const selection = run.stdout.split("\n")[0];
    expect(selection).toMatch(/^Selection: /);
    expect(selection).toContain("dimension all");
    expect(selection).toContain("no design-lint.config.json");
  });

  it("gives each base rule a detail path that exists", () => {
    expect(run.status, run.out).toBe(0);
    const base = new Set([...LINT, ...JUDGED]);
    const rows = run.stdout.split("\n").filter((line) => base.has(line.match(/^- (\S+) /)?.[1] ?? ""));
    expect(rows.length, "the list is empty").toBeGreaterThan(0);
    for (const row of rows) {
      const detail = row.match(/Detail: (\S+)/)?.[1] ?? "";
      expect(detail, `${row} names no detail`).not.toBe("");
      expect(fs.existsSync(detail), `${detail} does not exist`).toBe(true);
    }
  });
});

describe("a pass that names its dimension", () => {
  const run = list(product(), "--dimension", "polish");

  it("gets its own rules, every L0 rule, and no rule of another pass", () => {
    expect(run.status, run.out).toBe(0);
    const ids = ruleIds(run.stdout);
    expect(ids, "no polish rule TYP-2a").toContain("TYP-2a");
    expect(ids, "a motion rule is on the polish list").not.toContain("MOT-1a");
    expect(L0.length, "the rule files hold no L0 rule").toBeGreaterThan(0);
    expect(L0.filter((code) => !ids.includes(code)), "these L0 rules are missing").toEqual([]);
  });
});

/* Contract item 2: an unknown rule code stops the run. */
describe("a product config that names a rule code that does not exist", () => {
  const run = list(product({ config: { select: ["CNT-99"] } }));

  it("stops, names the code, and prints no rules", () => {
    expect(run.status).not.toBe(0);
    expect(run.out).toMatch(/unknown rule code CNT-99/);
    expect(ruleIds(run.stdout)).toEqual([]);
  });
});

/* Contract item 3: a placeholder control stays reachable. */
describe("a placeholder control that stays in catalog.yaml", () => {
  it("is on the list of a run with no dimension", () => {
    const run = list(product());
    expect(run.status, run.out).toBe(0);
    expect(PLACEHOLDERS.length, "catalog.yaml holds no placeholder control").toBeGreaterThan(0);
    const ids = ruleIds(run.stdout);
    expect(PLACEHOLDERS.filter((id) => !ids.includes(id)), "these placeholder controls are missing").toEqual([]);
  });

  it("can be on the list of a pass that names its dimension", () => {
    const run = list(product(), "--dimension", "polish");
    expect(run.status, run.out).toBe(0);
    expect(ruleIds(run.stdout).some((id) => PLACEHOLDERS.includes(id)), "the polish list has no placeholder control").toBe(true);
  });
});

/* Contract item 4: an old code resolves. */
describe("a product config that names an old catalogue code", () => {
  const run = list(product({ config: { select: ["CNT-12"] } }));

  it("gets the rules that redirects.yaml maps the code to", () => {
    expect(run.status, run.out).toBe(0);
    const ids = ruleIds(run.stdout);
    const mapped = redirects.codes["CNT-12"] ?? [];
    expect(mapped.length, "redirects.yaml has no codes for CNT-12").toBeGreaterThan(0);
    expect(mapped.filter((code) => !ids.includes(code)), "these mapped rules are missing").toEqual([]);
    expect(ids, "CNT-12 itself is on the list").not.toContain("CNT-12");
  });

  it("selects nothing beyond those rules and the L0 floor", () => {
    expect(run.status, run.out).toBe(0);
    const allowed = new Set([...(redirects.codes["CNT-12"] ?? []), ...L0]);
    expect(ruleIds(run.stdout).filter((code) => !allowed.has(code))).toEqual([]);
  });
});
