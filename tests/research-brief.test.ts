import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* Structural checks for dx-design-research-brief after it moved its guidance
   into references read on demand. A skill run writes the plan, so nothing here
   exercises a live run; the eval suite does that. These guard the properties
   that would silently regress instead: that the 12 components keep their order
   and their guidance, that the goal gate sits before any writing, and that a
   run reads only the guidance its study type and its inputs need. See issue
   #462. */

const SKILL_DIR = "plugins/dx-harness/skills/design/dx-design-research-brief";
const SKILL = `${SKILL_DIR}/SKILL.md`;
const COMPONENTS = `${SKILL_DIR}/references/components.md`;

function read(file: string) {
  const full = path.join(process.cwd(), file);
  return fs.readFileSync(full, "utf8");
}

/* The 12 components in plan order, each with the output heading that carries
   it. Hypotheses and assumptions share one component and take two headings. */
const PLAN = [
  { component: "Project background", headings: ["PROJECT BACKGROUND"] },
  { component: "Internal stakeholders", headings: ["INTERNAL STAKEHOLDERS"] },
  { component: "Hypotheses and assumptions", headings: ["HYPOTHESES", "ASSUMPTIONS"] },
  { component: "Research statement and goals", headings: ["RESEARCH STATEMENT", "RESEARCH GOALS"] },
  { component: "Success criteria", headings: ["SUCCESS CRITERIA"] },
  { component: "Methodology", headings: ["METHODOLOGY"] },
  { component: "UX metrics", headings: ["UX METRICS"] },
  { component: "Participants and recruitment", headings: ["PARTICIPANTS AND RECRUITMENT"] },
  { component: "Deliverables and next steps", headings: ["DELIVERABLES AND NEXT STEPS"] },
  { component: "Approximate timeline", headings: ["APPROXIMATE TIMELINE"] },
  { component: "Discussion guide or task script", headings: ["DISCUSSION GUIDE / TASK SCRIPT"] },
  { component: "Resources", headings: ["RESOURCES"] },
];

function headingLines(text: string) {
  return text.split("\n").filter((line) => /^#{2,3} /.test(line));
}

function linkLines(text: string, file: string) {
  return text.split("\n").filter((line) => line.includes(`](references/${file})`));
}

describe("the plan has all 12 components", () => {
  it("gives each component a guidance section in components.md, in plan order", () => {
    const guidance = headingLines(read(COMPONENTS));
    const positions = PLAN.map(({ component }) => guidance.findIndex((line) => line.includes(component)));
    positions.forEach((position, i) => expect(position, PLAN[i].component).toBeGreaterThan(-1));
    expect([...positions].sort((a, b) => a - b)).toEqual(positions);
  });

  it("gives each component its output heading, in plan order", () => {
    const components = read(COMPONENTS);
    const positions = PLAN.flatMap(({ headings }) =>
      headings.map((heading) => components.search(new RegExp(`^${heading.replace("/", "\\/")}$`, "m"))),
    );
    positions.forEach((position) => expect(position).toBeGreaterThan(-1));
    expect([...positions].sort((a, b) => a - b)).toEqual(positions);
  });

  it("keeps the guidance and the output format out of SKILL.md", () => {
    const skill = read(SKILL);
    expect(skill).not.toBe("");
    expect(skill).not.toMatch(/^RESEARCH PLAN: /m);
    expect(skill).not.toMatch(/^PROJECT BACKGROUND$/m);
  });
});

describe("a request with no research goal gets a question first", () => {
  it("stops for the research goal before the step that writes the plan", () => {
    const skill = read(SKILL);
    const gate = skill.search(/no research goal/i);
    const write = skill.indexOf("](references/components.md)");
    expect(gate).toBeGreaterThan(-1);
    expect(write).toBeGreaterThan(-1);
    expect(gate).toBeLessThan(write);
  });

  it("links the intake form only from the branch that asks for the goal", () => {
    const links = linkLines(read(SKILL), "intake.md");
    expect(links.length, "SKILL.md does not link intake.md").toBeGreaterThan(0);
    for (const line of links) expect(line, "intake.md is linked outside the stakeholder branch").toMatch(/stakeholder/i);
  });
});

describe("a run reads only the guidance its study type needs", () => {
  it("links each study-type reference only from the line for its study type", () => {
    const skill = read(SKILL);
    for (const type of ["evaluative", "generative"]) {
      const links = linkLines(skill, `${type}.md`);
      expect(links.length, `SKILL.md does not link ${type}.md`).toBeGreaterThan(0);
      for (const line of links) expect(line, `${type}.md is linked outside its study-type line`).toMatch(new RegExp(`^- .*-> ${type}`));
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

  it("links the components reference", () => {
    expect(read(SKILL)).toContain("](references/components.md)");
  });
});
