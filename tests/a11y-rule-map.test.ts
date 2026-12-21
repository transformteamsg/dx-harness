import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { parse } from "yaml";

/* checks/a11y-rule-map.json maps each axe rule that rendered-check.py runs to
   the base rule it decides. rendered-check.py's self-test runs on a frozen map,
   so these hold the live map against the live rule files. */

const ROOT = process.cwd();
const RULES = path.join(ROOT, "plugins/dx-harness/standards/rules");
const MAP = JSON.parse(fs.readFileSync(path.join(ROOT, "plugins/dx-harness/checks/a11y-rule-map.json"), "utf8")) as {
  rules: Record<string, string>;
  aria_prefix_control: string;
  layers: Record<string, string[]>;
};

interface LintRule {
  code: string;
  tier?: string;
  engine?: string;
}

const lintRules: LintRule[] = fs
  .readdirSync(RULES, { recursive: true, encoding: "utf8" })
  .filter((file) => file.endsWith(".md") && !/(README|MAPPING)\.md$/.test(file))
  .map((file) => {
    const match = /^---\n([\s\S]*?)\n---\n/.exec(fs.readFileSync(path.join(RULES, file), "utf8"));
    return (match ? parse(match[1]) : {}) as LintRule;
  })
  .filter((rule) => rule.code);
const byCode = new Map(lintRules.map((rule) => [rule.code, rule]));

const axeRows = Object.entries(MAP.rules)
  .filter(([row]) => row.startsWith("axe/"))
  .map(([row, code]) => [row.slice("axe/".length), code] as const);
const layer = MAP.layers["axe-rendered"] ?? [];

/* The axe rule names in a rule file's engine field, such as
   "axe `image-alt`, `svg-img-alt`". */
function axeNames(rule: LintRule | undefined): string[] {
  const engine = String(rule?.engine ?? "");
  return engine.startsWith("axe") ? engine.slice("axe".length).match(/[a-z][a-z0-9-]+/g) ?? [] : [];
}

describe("the rule map", () => {
  it("has axe rows and a rendered layer to check", () => {
    expect(lintRules.length, "no rule file was read").toBeGreaterThan(0);
    expect(axeRows.length, "the map has no axe row").toBeGreaterThan(0);
    expect(layer.length, "the map lists no control for the axe-rendered layer").toBeGreaterThan(0);
  });

  it("names only base rules that have a tier", () => {
    const named = [...Object.values(MAP.rules), ...layer, MAP.aria_prefix_control];
    expect(named.filter((code) => !/^L[012]$/.test(String(byCode.get(code)?.tier))), "no rule file with a tier").toEqual([]);
  });

  it("maps each axe row to the base rule whose engine names that axe rule", () => {
    expect(axeRows.filter(([name, code]) => !axeNames(byCode.get(code)).includes(name))).toEqual([]);
  });

  it("gives each control the rendered layer claims at least one rule or evaluation", () => {
    const decided = new Set([...Object.values(MAP.rules), MAP.aria_prefix_control]);
    expect(layer.filter((code) => !decided.has(code))).toEqual([]);
  });
});
