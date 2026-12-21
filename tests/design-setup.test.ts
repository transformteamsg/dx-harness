import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* dx-design-setup states no setup step of its own: SKILL.md sends the run to
   the setup.md checklist. `shared-rules-once.test.ts` holds the install-consent
   rule to setup.md. See issue #501. */

const SKILL_DIR = "plugins/dx-harness/skills/design/dx-design-setup";
const SKILL = `${SKILL_DIR}/SKILL.md`;

function read(file: string) {
  return fs.readFileSync(path.join(process.cwd(), file), "utf8");
}

describe("SKILL.md leaves the setup steps to setup.md", () => {
  it("SKILL.md sends the run to the setup.md checklist", () => {
    expect(read(SKILL)).toMatch(/`setup\.md`/);
  });
});
