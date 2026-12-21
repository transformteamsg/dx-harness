import { describe, expect, it } from "vitest";

describe("the experimental axe rule of WO-16a", () => {
  it("is not tagged experimental in the installed axe-core, so runOnly runs it", async () => {
    const axe = (await import("axe-core")).default as { getRules(): { ruleId: string; tags: string[] }[] };
    const rule = axe.getRules().find((r) => r.ruleId === "label-content-name-mismatch");
    expect(rule?.tags).not.toContain("experimental");
  });
});
