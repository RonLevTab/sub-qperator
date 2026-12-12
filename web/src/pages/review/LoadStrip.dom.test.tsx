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

function labelsAt(width: number) {
  const original = globalThis.ResizeObserver;
  globalThis.ResizeObserver = class {
    constructor(private readonly callback: ResizeObserverCallback) {}
    observe() {
      this.callback([{ contentRect: { width } } as ResizeObserverEntry], this as unknown as ResizeObserver);
    }
    unobserve() {}
    disconnect() {}
  };
  Element.prototype.scrollIntoView = vi.fn();
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  try {
    act(() => root.render(<MemoryRouter><LoadStrip order={order} /></MemoryRouter>));
    const tabs = [...host.querySelectorAll("a")];
    return { text: tabs.map((a) => a.textContent), aria: tabs.map((a) => a.getAttribute("aria-label")) };
  } finally {
    act(() => root.unmount());
    host.remove();
    if (original) globalThis.ResizeObserver = original;
    else delete (globalThis as { ResizeObserver?: unknown }).ResizeObserver;
  }
}

it("names each tab Load N while the strip has room for every full label", () => {
  expect(labelsAt(2 * 88)).toEqual({ text: ["Load 1", "Load 2"], aria: ["Load 1", "Load 2"] });
});

it("drops the word Load on a strip too narrow for the full labels, keeping it for screen readers", () => {
  expect(labelsAt(2 * 88 - 1)).toEqual({ text: ["1", "2"], aria: ["Load 1", "Load 2"] });
});
