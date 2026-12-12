import { describe, expect, it } from "vitest";
import { clock, humanize } from "./format";

describe("clock", () => {
  it("counts seconds under an hour, then hours and minutes, then days", () => {
    expect(clock(-5000)).toBe("0:00");
    expect(clock(61_000)).toBe("1:01");
    expect(clock(3_599_000)).toBe("59:59");
    expect(clock(3_600_000)).toBe("1 h");
    expect(clock((2 * 3600 + 5 * 60 + 30) * 1000)).toBe("2 h 5 min");
    expect(clock(15988 * 60_000 + 23_000)).toBe("11 d");
  });
});

describe("humanize", () => {
  it("reads a setting key as a label, known acronyms in capitals", () => {
    expect(humanize("ssl")).toBe("SSL");
    expect(humanize("url")).toBe("URL");
    expect(humanize("base_url")).toBe("Base URL");
    expect(humanize("starttls")).toBe("STARTTLS");
    expect(humanize("poll_seconds")).toBe("Poll seconds");
  });
});
