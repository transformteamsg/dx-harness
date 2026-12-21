import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* Structural checks for dx-design-research-brief after it moved its guidance
   into references read on demand. A skill run writes the plan, so nothing here
   exercises a live run; the eval suite does that. These guard the properties
   that would silently regress instead: that the components keep their order
   and their output headings, that the goal gate sits before any writing, and
   that a run reads only the guidance its study type and its inputs need. The
   eval case missing-goal-asked-first exercises the goal gate. See issue #462. */

const SKILL_DIR = "plugins/dx-harness/skills/design/dx-design-research-brief";
const SKILL = `${SKILL_DIR}/SKILL.md`;
const COMPONENTS = `${SKILL_DIR}/references/components.md`;

function read(file: string) {
  const full = path.join(process.cwd(), file);
  return fs.readFileSync(full, "utf8");
}

/* The `### N. <component>` guidance headings, in file order. */
function components(text: string) {
  return [...text.matchAll(/^### (\d+)\. (.+)$/gm)].map((m) => ({ number: Number(m[1]), name: m[2].trim() }));
}

/* The upper-case output headings below the output format heading, less the
   plan title line. */
function outputHeadings(text: string) {
  const format = text.indexOf("## Output format");
  if (format === -1) return [];
  return text.slice(format).split("\n").filter((line) => /^[A-Z][A-Z /]*[A-Z]$/.test(line.trim()));
}

/* The `## N. ` steps of SKILL.md, each from its heading to the next. */
function steps(text: string) {
  return text.split(/\n(?=## \d+\. )/).filter((part) => /^## \d+\. /.test(part));
}

function linkLines(text: string, file: string) {
  return text.split("\n").filter((line) => line.includes(`](references/${file})`));
}

describe("the plan has its components in a fixed order", () => {
  it("numbers the guidance sections in components.md in one unbroken sequence", () => {
    const numbers = components(read(COMPONENTS)).map(({ number }) => number);
    expect(numbers.length, `${COMPONENTS} has no numbered component`).toBeGreaterThan(0);
    expect(numbers, "the components are not numbered 1 to n").toEqual(numbers.map((_, index) => index + 1));
  });

  /* A component and its output heading open with the same word, as
     "Project background" and PROJECT BACKGROUND do. */
  it("gives each component an output heading, in plan order", () => {
    const text = read(COMPONENTS);
    const output = outputHeadings(text);
    expect(output.length, `${COMPONENTS} has no output heading under "## Output format"`).toBeGreaterThan(0);
    const positions = components(text).map(({ name }) => {
      const word = name.split(" ")[0].toUpperCase();
      return { name, at: output.findIndex((line) => line.trim().split(" ")[0] === word) };
    });
    for (const { name, at } of positions) expect(at, `"${name}" has no output heading`).toBeGreaterThan(-1);
    const order = positions.map(({ at }) => at);
    expect([...order].sort((a, b) => a - b), "the output headings are not in plan order").toEqual(order);
  });
});

describe("a request with no research goal gets a question first", () => {
  it("asks for the missing inputs in a step before the step that writes the plan", () => {
    const all = steps(read(SKILL));
    const ask = all.findIndex((step) => step.includes("](references/intake.md)"));
    const write = all.findIndex((step) => step.includes("](references/components.md)"));
    expect(ask, "no step of SKILL.md links intake.md").toBeGreaterThan(-1);
    expect(write, "no step of SKILL.md links components.md").toBeGreaterThan(-1);
    expect(ask, "the intake form is linked in or after the step that writes the plan").toBeLessThan(write);
  });

  it("links the intake form from one step only", () => {
    const all = steps(read(SKILL));
    const linking = all.filter((step) => step.includes("](references/intake.md)"));
    expect(linking.length, "intake.md is linked from more than one step, or from none").toBe(1);
  });
});

describe("a run reads only the guidance its study type needs", () => {
  it("links each study-type reference only from the line for its study type", () => {
    const skill = read(SKILL);
    for (const type of ["evaluative", "generative"]) {
      const links = linkLines(skill, `${type}.md`);
      expect(links.length, `SKILL.md does not link ${type}.md`).toBeGreaterThan(0);
      /* The line routes to the study type before it links the reference. */
      for (const line of links) {
        const route = line.slice(0, line.indexOf(`](references/${type}.md)`)).replace(/\[[^\]]*$/, "");
        expect(route, `${type}.md is linked from a line that does not route to the ${type} study type`).toMatch(new RegExp(`\\b${type}\\b`, "i"));
      }
    }
  });

  it("checks for a hybrid study before an evaluative one, so a hybrid study reads both references", () => {
    const skill = read(SKILL);
    const hybrid = skill.search(/^- .*-> hybrid/m);
    const evaluative = skill.search(/^- .*-> evaluative/m);
    expect(hybrid).toBeGreaterThan(-1);
    expect(evaluative).toBeGreaterThan(-1);
    expect(hybrid).toBeLessThan(evaluative);
  });
});
