import { describe, expect, it } from "vitest";
import { nextKey, segments } from "./highlight";

const parts = (text: string, spans: Parameters<typeof segments>[1]) =>
  segments(text, spans).map((s) => [s.text, s.keys.join("+")]);

describe("segments", () => {
  it("leaves text without spans whole", () => {
    expect(parts("Load in Genk", [])).toEqual([["Load in Genk", ""]]);
  });

  it("splits overlapping spans into shared and own pieces", () => {
    expect(parts("abcdefghij", [{ key: "a", start: 1, end: 6 }, { key: "b", start: 4, end: 8 }])).toEqual([
      ["a", ""],
      ["bcd", "a"],
      ["ef", "a+b"],
      ["gh", "b"],
      ["ij", ""],
    ]);
  });

  it("keeps a span nested inside another", () => {
    expect(parts("0123456789", [{ key: "outer", start: 0, end: 10 }, { key: "inner", start: 3, end: 5 }])).toEqual([
      ["012", "outer"],
      ["34", "outer+inner"],
      ["56789", "outer"],
    ]);
  });

  it("handles spans at both edges of the text", () => {
    expect(parts("24.000 kg PLT", [{ key: "w", start: 0, end: 9 }, { key: "p", start: 10, end: 13 }])).toEqual([
      ["24.000 kg", "w"],
      [" ", ""],
      ["PLT", "p"],
    ]);
  });

  it("ignores a span that starts past the end and clips one that runs over it", () => {
    expect(parts("short", [{ key: "gone", start: 9, end: 12 }, { key: "tail", start: 3, end: 40 }])).toEqual([
      ["sho", ""],
      ["rt", "tail"],
    ]);
  });

  it("ignores empty, inverted and negative spans", () => {
    const spans = [
      { key: "empty", start: 2, end: 2 },
      { key: "inverted", start: 4, end: 1 },
      { key: "negative", start: -3, end: 2 },
    ];
    expect(parts("hello", spans)).toEqual([["hello", ""]]);
  });

  it("gives nothing for empty text", () => {
    expect(segments("", [{ key: "a", start: 0, end: 1 }])).toEqual([]);
  });

  it("keeps the offsets of each piece", () => {
    expect(segments("abcdef", [{ key: "x", start: 2, end: 4 }]).map((s) => s.start)).toEqual([0, 2, 4]);
  });
});

describe("nextKey", () => {
  it("starts with the first field and cycles through the rest", () => {
    expect(nextKey(["a", "b", "c"], null)).toBe("a");
    expect(nextKey(["a", "b", "c"], "a")).toBe("b");
    expect(nextKey(["a", "b", "c"], "c")).toBe("a");
    expect(nextKey(["a", "b"], "z")).toBe("a");
  });
});
