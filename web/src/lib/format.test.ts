import { describe, expect, it } from "vitest";
import { humanize } from "./format";

describe("humanize", () => {
  it("reads a setting key as a label, known acronyms in capitals", () => {
    expect(humanize("ssl")).toBe("SSL");
    expect(humanize("url")).toBe("URL");
    expect(humanize("base_url")).toBe("Base URL");
    expect(humanize("starttls")).toBe("STARTTLS");
    expect(humanize("poll_seconds")).toBe("Poll seconds");
  });
});
