// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import type { OrderListItem } from "../../api/types";
import { AnalyticsPage } from "./AnalyticsPage";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

const order = (id: number, over: Partial<OrderListItem> = {}): OrderListItem => ({
  id,
  order_index: 0,
  order_count: 1,
  label: null,
  status: "review",
  status_reason: null,
  received_at: `2026-12-1${id}T10:00:00Z`,
  sender: "Ann <ann@a.example>",
  subject: `Load ${id}`,
  customer_code: "C1",
  customer_name: "Alpha",
  order_no: null,
  flags: 0,
  habit_fields: 2,
  filled: 8,
  total: 10,
  prompt_tokens: 1000,
  cached_tokens: 500,
  latency_s: 20,
  cost_usd: 0.02,
  triage_reason: null,
  triage_category: null,
  started_at: null,
  ...over,
});

async function show(items: OrderListItem[]) {
  const fetch = vi.fn(async (_url: string) => ({
    ok: true,
    status: 200,
    text: async () => JSON.stringify({ items, counts: {}, total: items.length }),
  }) as Response);
  vi.stubGlobal("fetch", fetch);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<AnalyticsPage />);
    await tick();
    await tick();
  });
  return { host, root, fetch };
}

it("shows six tiles and both panels from the orders list", async () => {
  const { host, root, fetch } = await show([
    order(1),
    order(2, { status: "approved", customer_name: "Bravo" }),
    order(3, { status: "not_order", customer_name: "Nobody" }),
  ]);
  expect(String(fetch.mock.calls[0][0])).toMatch(/^\/api\/orders\?.*limit=500/);
  const tiles = [...host.querySelectorAll(".tile")];
  expect(tiles.map((t) => t.querySelector(".tile__label")?.textContent)).toEqual([
    "Orders",
    "To review",
    "Fields filled",
    "Tokens per mail",
    "Time per mail",
    "Cost per order",
  ]);
  expect(tiles[0].querySelector(".tile__value")?.textContent).toBe("2");
  expect(tiles[0].textContent).toContain("from 3 mails");
  expect(tiles[1].querySelector(".tile__value")?.textContent).toBe("1");
  expect(tiles[1].textContent).toContain("1 approved");
  expect(tiles[2].textContent).toContain("16 of 20 on the orders read");
  expect(host.querySelector("#sources-title")?.textContent).toBe("Where the values came from");
  expect(host.querySelector("#customers-title")?.textContent).toBe("Orders by customer");
  expect([...host.querySelectorAll(".split__legend li .split__n")].map((n) => n.textContent)).toEqual(["12", "4", "4"]);
  const names = [...host.querySelectorAll(".hbars__name")].map((n) => n.textContent);
  expect(names).toEqual(["Alpha", "Bravo"]);
  expect(host.querySelector(".empty")).toBeNull();
  act(() => root.unmount());
});

it("says there are no orders yet when the list has none to count", async () => {
  const { host, root } = await show([order(1, { status: "not_order" })]);
  expect(host.querySelector(".empty__title")?.textContent).toBe("No orders yet.");
  expect(host.querySelector(".tile")).toBeNull();
  expect(host.querySelector("h1")?.textContent).toBe("Analytics");
  act(() => root.unmount());
});

it("shows the error when the list cannot be read", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: false, status: 500, text: async () => JSON.stringify({ detail: "the server is down" }) }) as Response),
  );
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<AnalyticsPage />);
    await tick();
    await tick();
  });
  expect(host.querySelector(".alert")).not.toBeNull();
  expect(host.querySelector(".tile")).toBeNull();
  act(() => root.unmount());
});
