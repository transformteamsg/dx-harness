import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* Properties that every skill folder must have, whatever the skill does. */

const SKILLS = "plugins/dx-harness/skills";

/* The keys CONTRIBUTING.md asks a `SKILL.md` to carry. A Claude-only key, such
   as `allowed-tools`, breaks the rule that the skills stay tool-neutral. */
const FRONTMATTER_KEYS = new Set(["name", "description"]);

function skillDirs(): string[] {
  return fs
    .readdirSync(path.join(process.cwd(), SKILLS), { withFileTypes: true })
    .filter((category) => category.isDirectory())
    .flatMap((category) =>
      fs
        .readdirSync(path.join(process.cwd(), SKILLS, category.name), { withFileTypes: true })
        .filter((skill) => skill.isDirectory())
        .map((skill) => `${SKILLS}/${category.name}/${skill.name}`),
    )
    .sort();
}

/* A missing file throws, so a negative assertion cannot pass on it. */
function read(file: string) {
  return fs.readFileSync(path.join(process.cwd(), file), "utf8");
}

describe("every SKILL.md frontmatter", () => {
  const files = skillDirs().map((dir) => `${dir}/SKILL.md`);

  it("finds the skills", () => {
    expect(files.length).toBeGreaterThan(0);
  });

  it.each(files)("%s carries only the allowed keys", (file) => {
    const block = read(file).match(/^---\n([\s\S]*?)\n---/)?.[1];
    expect(block, `${file} has no frontmatter`).toBeDefined();
    /* Top-level keys only. Read by line rather than parsed, so a description
       that is not valid YAML still has its keys checked. */
    const keys = block!.split("\n").flatMap((line) => line.match(/^([^\s#][^:]*):/)?.[1] ?? []);
    expect(keys.length, `${file} has an empty frontmatter`).toBeGreaterThan(0);
    for (const key of keys) {
      expect(FRONTMATTER_KEYS.has(key), `${file} has the frontmatter key "${key}"`).toBe(true);
    }
  });
});

/* A reader grades a skill run against its eval suite, so a case with no prompt
   or no expected output cannot be graded. */
describe("every eval suite", () => {
  type Case = { id?: unknown; prompt?: string; expected_output?: string };
  const suites = skillDirs()
    .map((dir) => `${dir}/evals/evals.json`)
    .filter((file) => fs.existsSync(path.join(process.cwd(), file)));

  it("finds the eval suites", () => {
    expect(suites.length).toBeGreaterThan(0);
  });

  it.each(suites)("%s gives every case a unique id, a prompt, and an expected output", (file) => {
    const cases: Case[] = JSON.parse(read(file)).evals ?? [];
    expect(cases.length, `${file} has no cases`).toBeGreaterThan(0);
    for (const evalCase of cases) {
      const label = `${file} case ${String(evalCase.id)}`;
      expect(evalCase.id, `${label} has no id`).toBeDefined();
      expect(evalCase.prompt, `${label} has no prompt`).toBeTruthy();
      expect(evalCase.expected_output, `${label} has no expected output`).toBeTruthy();
    }
    const ids = cases.map((evalCase) => evalCase.id);
    expect(new Set(ids).size, `${file} repeats an id`).toBe(ids.length);
  });
});
