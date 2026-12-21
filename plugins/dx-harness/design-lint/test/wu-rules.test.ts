import { describe, expect, it } from "vitest";
import { validLanguageTag } from "../src/modules/wu/lang.ts";
import { wu14a } from "../src/modules/wu/flows.ts";
import { isCredentialField } from "../src/modules/wu/scripts.ts";

/* The checks of WU that have no fixture. */

describe("validLanguageTag", () => {
  it("accepts well-formed tags", () => {
    for (const t of ["en", "en-SG", "zh-Hans-CN", "ms", "x-private"]) expect(validLanguageTag(t)).toBe(true);
  });
  it("rejects malformed tags", () => {
    for (const t of ["", "english", "en_SG", "e", "en-"]) expect(validLanguageTag(t)).toBe(false);
  });
});

describe("WU-14a", () => {
  const verdict = (methods: string[]) => {
    const params = { authMethods: methods, accessibleMethods: ["passkey", "otp-sms"] };
    const [c] = wu14a.locate({ files: [], root: ".", params }) as never[];
    return wu14a.decide(c, params);
  };
  it("passes when one method is accessible", () => expect(verdict(["password", "passkey"])).toBeNull());
  it("passes when the service has no login", () => expect(verdict([])).toBeNull());
  it("fails when every method needs memory or transcription", () => expect(verdict(["password", "captcha"])).toMatch(/memory or transcription/));
});

describe("isCredentialField", () => {
  it("recognises password and code fields", () => {
    expect(isCredentialField({ tag: "input", attrs: { type: "password" } })).toBe(true);
    expect(isCredentialField({ tag: "input", attrs: { name: "otp" } })).toBe(true);
    expect(isCredentialField({ tag: "input", attrs: { name: "email", type: "email" } })).toBe(false);
  });
});
