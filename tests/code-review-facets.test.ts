import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { parse } from "yaml";

/* Structural checks for the facets of `dx-code-review`. A review run dispatches
   the facets, so nothing here can exercise one against a pull request; the eval
   suites grade that. These guard what drifts silently instead: an angle defined
   in two facets, a facet that posts on its own, and a routing prompt that the
   facet's own text already carries. See issue #374. */

const HARNESS = "plugins/dx-harness";
const ENGINEERING = `${HARNESS}/skills/engineering`;
const ORCHESTRATOR = `${ENGINEERING}/dx-code-review`;
const PROCEDURE = `${HARNESS}/procedures/review-facet.md`;

/* A missing file throws, so a negative assertion cannot pass on it. */
function read(file: string) {
  return fs.readFileSync(path.join(process.cwd(), file), "utf8");
}

/* Listed at collection time for it.each, so the non-empty guard is its own test
   below rather than an expect here. */
const FACETS = fs
  .readdirSync(path.join(process.cwd(), ENGINEERING))
  .filter((name) => name.startsWith("dx-code-review-"));

function facets() {
  expect(FACETS.length, "no dx-code-review-* facet skill exists").toBeGreaterThan(1);
  return FACETS;
}

function frontmatter(file: string) {
  const match = read(file).match(/^---\n([\s\S]*?)\n---\n/);
  expect(match, `${file} has no frontmatter`).not.toBeNull();
  return { raw: match![1], data: parse(match![1]) as { name: string; description: string } };
}

/* SKILL.md and every file under references/: the text a facet run reads. */
function facetFiles(facet: string) {
  const dir = `${ENGINEERING}/${facet}`;
  const references = fs.existsSync(path.join(process.cwd(), dir, "references"))
    ? fs.readdirSync(path.join(process.cwd(), dir, "references")).map((name) => `${dir}/references/${name}`)
    : [];
  return [`${dir}/SKILL.md`, ...references];
}

/* An angle is a `###` heading in a facet reference file whose name ends in
   `-angle.md` or `-angles.md`. */
function definedAngles() {
  const found: { angle: string; facet: string }[] = [];
  for (const facet of facets()) {
    for (const file of facetFiles(facet).filter((file) => /-angles?\.md$/.test(file))) {
      for (const match of read(file).matchAll(/^### (.+)$/gm)) {
        found.push({ angle: match[1].trim(), facet });
      }
    }
  }
  expect(found.length, "no facet defines an angle").toBeGreaterThan(0);
  return found;
}

describe("each facet is placed and described as a sibling skill", () => {
  it("more than one facet skill exists", () => {
    facets();
  });

  it.each(FACETS)("%s has a name matching its folder", (facet) => {
    expect(frontmatter(`${ENGINEERING}/${facet}/SKILL.md`).data.name).toBe(facet);
  });

  it.each(FACETS)("%s has a single-quoted description", (facet) => {
    const { raw } = frontmatter(`${ENGINEERING}/${facet}/SKILL.md`);
    expect(raw, `${facet} does not single-quote its description`).toMatch(/^description: '/m);
  });
});

describe("each angle belongs to exactly one facet", () => {
  it("no angle is defined in two facets", () => {
    const seen = new Map<string, string>();
    for (const { angle, facet } of definedAngles()) {
      expect(seen.get(angle), `${angle} is defined in ${seen.get(angle)} and ${facet}`).toBeUndefined();
      seen.set(angle, facet);
    }
  });

  it("each facet's SKILL.md names every angle it defines", () => {
    for (const { angle, facet } of definedAngles()) {
      expect(read(`${ENGINEERING}/${facet}/SKILL.md`), `${facet} does not name ${angle}`).toContain(angle);
    }
  });

  it("the orchestrator's SKILL.md names every facet", () => {
    const skill = read(`${ORCHESTRATOR}/SKILL.md`);
    for (const facet of facets()) {
      expect(skill, `dx-code-review does not name ${facet}`).toContain(facet);
    }
  });
});

/* A facet returns findings and the orchestrator posts once, so a facet that
   posts on its own sends the author a second review and a second summary. */
const POSTING = [
  /\/pulls\/[^\s"']*\/reviews/,
  /\/pulls\/[^\s"']*\/comments/,
  /resolveReviewThread/,
  /addPullRequestReview/,
  /gh pr (comment|review)\b/,
  /glab mr (note|comment)\b/,
];

describe("a facet never posts", () => {
  it("the orchestrator's files carry the posting commands this test looks for", () => {
    const orchestrator = [
      `${ORCHESTRATOR}/SKILL.md`,
      ...fs.readdirSync(path.join(process.cwd(), ORCHESTRATOR, "references")).map(
        (name) => `${ORCHESTRATOR}/references/${name}`,
      ),
    ]
      .map(read)
      .join("\n");
    expect(POSTING.some((pattern) => pattern.test(orchestrator))).toBe(true);
  });

  it.each(FACETS)("%s carries no posting or thread-resolution command", (facet) => {
    for (const file of facetFiles(facet)) {
      for (const pattern of POSTING) {
        expect(read(file), `${file} posts: ${pattern}`).not.toMatch(pattern);
      }
    }
  });
});

/* The orchestrator starts each facet from its agent definition, and the model
   field there is the model that facet runs on. plugin.json lists each agent
   file, so a definition it does not list never loads. See issue #635. */
describe("each facet has an agent definition that declares its model", () => {
  const manifest: { agents?: string[] } = JSON.parse(read(`${HARNESS}/.claude-plugin/plugin.json`));

  it.each(FACETS)("%s has an agent definition of the same name", (facet) => {
    expect(frontmatter(`${HARNESS}/agents/${facet}.md`).data.name).toBe(facet);
  });

  it.each(FACETS)("%s declares a model in its agent definition", (facet) => {
    const { data } = frontmatter(`${HARNESS}/agents/${facet}.md`);
    const model = (data as { model?: unknown }).model;
    expect(typeof model === "string" && model.trim() !== "", `${facet} declares no model`).toBe(true);
  });

  it.each(FACETS)("%s has its agent definition registered in plugin.json", (facet) => {
    expect(manifest.agents ?? [], `plugin.json does not register ${facet}`).toContain(`./agents/${facet}.md`);
  });
});

describe("the facets share one procedure", () => {
  it.each(FACETS)("%s links the shared facet procedure", (facet) => {
    expect(read(`${ENGINEERING}/${facet}/SKILL.md`)).toContain("procedures/review-facet.md");
  });

  /* How a review reads the reviewed repository at the head commit: one home,
     so the orchestrator's verification and every facet read the same way. */
  it("the read rule is stated in the procedure and in no review skill file", () => {
    expect(read(PROCEDURE)).toContain("git clone --no-checkout");
    for (const file of [`${ORCHESTRATOR}/SKILL.md`, ...facets().flatMap(facetFiles)]) {
      expect(read(file), `${file} restates the read rule`).not.toContain("git clone --no-checkout");
    }
  });
});

describe("each facet has a routing eval suite", () => {
  type Case = { id: number; name: string; prompt: string; expected_output: string; assertions: unknown[] };

  /* skill-files.test.ts checks the id, the prompt, and the expected output of
     every eval suite. */
  it.each(FACETS)("%s gives every routing case an assertion", (facet) => {
    const suite: { evals: Case[] } = JSON.parse(read(`${ENGINEERING}/${facet}/evals/evals.json`));
    expect(suite.evals.length).toBeGreaterThan(0);
    for (const evalCase of suite.evals) {
      expect(evalCase.assertions.length, `case ${evalCase.name} has no assertion`).toBeGreaterThan(0);
    }
  });

  /* A prompt the facet already carries measures lookup, not routing, per
     "How to verify a skill" in procedures/skill-prose.md. */
  it.each(FACETS)("%s routes on prompts its own text does not carry", (facet) => {
    const suite: { evals: Case[] } = JSON.parse(read(`${ENGINEERING}/${facet}/evals/evals.json`));
    const text = facetFiles(facet).map(read).join("\n").toLowerCase();
    expect(suite.evals.length).toBeGreaterThan(0);
    for (const evalCase of suite.evals) {
      expect(text, `${facet} carries the prompt of ${evalCase.name}`).not.toContain(evalCase.prompt.toLowerCase());
    }
  });
});
