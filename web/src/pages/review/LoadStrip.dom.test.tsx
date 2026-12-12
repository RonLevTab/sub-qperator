// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { OrderDetail } from "../../api/types";
import { LoadStrip } from "./LoadStrip";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const order = {
  id: "o-2",
  order_index: 1,
  order_count: 2,
  siblings: [
    { id: "o-1", order_index: 0, status: "review", label: "Genk to Milan" },
    { id: "o-2", order_index: 1, status: "approved", label: "Genk to Turin" },
  ],
} as unknown as OrderDetail;

afterEach(() => vi.restoreAllMocks());

it("leaves the page without an error when scrollIntoView returns a Promise", () => {
  // Current Chrome returns a Promise here.
  const scroll = vi.fn(() => Promise.resolve());
  Element.prototype.scrollIntoView = scroll as unknown as Element["scrollIntoView"];
  const errors = vi.spyOn(console, "error").mockImplementation(() => {});
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() => root.render(<MemoryRouter><LoadStrip order={order} /></MemoryRouter>));
  expect(host.querySelectorAll("a")).toHaveLength(2);
  expect(scroll).toHaveBeenCalledTimes(1);
  expect(() => act(() => root.unmount())).not.toThrow();
  expect(errors).not.toHaveBeenCalled();
  host.remove();
});
