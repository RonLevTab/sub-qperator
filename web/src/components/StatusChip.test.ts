import { expect, it, vi } from "vitest";
import { waitOf } from "./StatusChip";

it("says what an order without a reading waits for", () => {
  expect(waitOf("running", "live")).toBe("reading");
  expect(waitOf("queued", "live")).toBe("queue");
  expect(waitOf("received", "replay")).toBe("queue");
  expect(waitOf("queued", "none")).toBe("no-model");
  expect(waitOf("received", "none")).toBe("no-model");
});

it("says the static demo kept no reading, whatever the order's status", async () => {
  vi.resetModules();
  vi.doMock("../lib/env", () => ({ STATIC: true }));
  const demo = await import("./StatusChip");
  expect(demo.waitOf("running", "replay")).toBe("unrecorded");
  expect(demo.waitOf("queued", "none")).toBe("unrecorded");
  vi.doUnmock("../lib/env");
});
