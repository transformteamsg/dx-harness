import { describe, expect, it } from "vitest";
import { checkVtt } from "../src/modules/wp/a.ts";

describe("checkVtt", () => {
  it("accepts a valid file with a note and cue settings", () => {
    const text = "WEBVTT - title\n\nNOTE a note\n\nid\n00:00.000 --> 00:01.000 align:start\n<b>Hi</b>\n";
    expect(checkVtt(text, 2, 42)).toEqual([]);
  });
  it("accepts an hour in a timestamp", () => {
    expect(checkVtt("WEBVTT\n\n01:00:00.000 --> 01:00:02.000\nHi\n", 2, 42)).toEqual([]);
  });
  it("reports a cue that ends before it starts", () => {
    expect(checkVtt("WEBVTT\n\n00:02.000 --> 00:01.000\nHi\n", 2, 42)).toHaveLength(1);
  });
});
