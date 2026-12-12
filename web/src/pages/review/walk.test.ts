import { describe, expect, it } from "vitest";
import { neighbours } from "./walk";

describe("neighbours", () => {
  it("finds the orders either side, and none past the ends", () => {
    expect(neighbours(["a", "b", "c"], "b")).toEqual({ prev: "a", next: "c" });
    expect(neighbours(["a", "b", "c"], "a")).toEqual({ prev: undefined, next: "b" });
    expect(neighbours(["a", "b", "c"], "c")).toEqual({ prev: "b", next: undefined });
  });

  it("has nothing for an order the queue does not list", () => {
    expect(neighbours(["a", "b"], "z")).toEqual({});
  });
});
