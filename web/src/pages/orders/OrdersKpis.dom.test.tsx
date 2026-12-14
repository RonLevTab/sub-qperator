// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeAll, expect, it, vi } from "vitest";
import type { OrderListItem } from "../../api/types";
import { OrdersKpis } from "./OrdersKpis";
import { OrdersPage } from "./OrdersPage";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

beforeAll(() => {
  Element.prototype.scrollIntoView ??= () => {};
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.removeAttribute("open");
  };
});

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
  received_at: `2026-12-1${id % 10}T10:00:00Z`,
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

const body = (items: OrderListItem[]) => JSON.stringify({ items, counts: {}, total: items.length });

/** A fetch that answers the orders list with `items`, filtered by the query's status like the server. */
function serve(items: () => OrderListItem[]) {
  const fetch = vi.fn(async (url: string) => {
    const status = new URL(url, "http://x").searchParams.get("status");
    const list = items().filter((o) => !status || o.status === status);
    return { ok: true, status: 200, text: async () => body(list) } as Response;
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  return { host, root: createRoot(host) };
}

async function settle() {
  for (let i = 0; i < 4; i++) await tick();
}

const strip = (host: HTMLElement) => host.querySelector('section[aria-label="This desk at a glance"]');
const tiles = (host: HTMLElement) =>
  [...host.querySelectorAll('section[aria-label="This desk at a glance"] .kpi')].map((t) =>
    [".kpi__label", ".kpi__value", ".kpi__note"].map((c) => t.querySelector(c)?.textContent),
  );

it("shows six tiles with values and notes from every order", async () => {
  const fetch = serve(() => [
    order(1, { prompt_tokens: 12000, cached_tokens: 3000, latency_s: 30, cost_usd: 0.04 }),
    order(2, { status: "approved", filled: 10, habit_fields: 5, prompt_tokens: 8000, cached_tokens: 7000, latency_s: 10 }),
    order(3, { status: "not_order", prompt_tokens: null, cached_tokens: null, latency_s: null, cost_usd: null }),
  ]);
  const { host, root } = mount();
  await act(async () => {
    root.render(<OrdersKpis version={1} />);
    await settle();
  });
  expect(String(fetch.mock.calls[0][0])).toMatch(/^\/api\/orders\?.*limit=500/);
  // fields over review + approved: filled 18 of 20 (90%), habit 7 of 20 (35%);
  // tokens 20000 over two readings (10K a mail), cached 10000 (50%); 40 s over two (20 s); cost 0.06 over two orders
  expect(tiles(host)).toEqual([
    ["Orders", "2", "from 3 mails"],
    ["To review", "1", "1 approved"],
    ["Fields filled", "90%", "35% from the desk's habit"],
    ["Tokens per mail", "10K", "50% from the cache"],
    ["Time per mail", "20 s", "one Savant request"],
    ["Cost per order", "$0.030", "$0.060 in all"],
  ]);
  act(() => root.unmount());
});

it('says "failed" only when an order failed or is held', async () => {
  serve(() => [order(1), order(2, { status: "failed" }), order(3, { status: "held" })]);
  const { host, root } = mount();
  await act(async () => {
    root.render(<OrdersKpis version={1} />);
    await settle();
  });
  expect(tiles(host)[1]).toEqual(["To review", "1", "0 approved, 2 failed"]);
  act(() => root.unmount());

  serve(() => [order(1), order(2, { status: "approved" })]);
  const again = mount();
  await act(async () => {
    again.root.render(<OrdersKpis version={1} />);
    await settle();
  });
  expect(tiles(again.host)[1]).toEqual(["To review", "1", "1 approved"]);
  expect(again.host.textContent).not.toMatch(/failed/);
  act(() => again.root.unmount());
});

it('says "from 1 mail" for one mail and "from 2 mails" for two', async () => {
  const mail = { received_at: "2026-12-10T10:00:00Z", sender: "Ann <ann@a.example>", subject: "Two loads" };
  serve(() => [order(1, mail), order(2, { ...mail, order_index: 1, order_count: 2 })]);
  const one = mount();
  await act(async () => {
    one.root.render(<OrdersKpis version={1} />);
    await settle();
  });
  expect(tiles(one.host)[0]).toEqual(["Orders", "2", "from 1 mail"]);
  act(() => one.root.unmount());

  serve(() => [order(1), order(2)]);
  const two = mount();
  await act(async () => {
    two.root.render(<OrdersKpis version={1} />);
    await settle();
  });
  expect(tiles(two.host)[0]).toEqual(["Orders", "2", "from 2 mails"]);
  act(() => two.root.unmount());
});

it("renders nothing when there are no orders, not even mails that are not an order", async () => {
  serve(() => [order(1, { status: "not_order" })]);
  const { host, root } = mount();
  await act(async () => {
    root.render(<OrdersKpis version={1} />);
    await settle();
  });
  expect(strip(host)).toBeNull();
  expect(host.innerHTML).toBe("");
  act(() => root.unmount());
});

it("renders nothing while the list is loading", async () => {
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));
  const { host, root } = mount();
  await act(async () => {
    root.render(<OrdersKpis version={1} />);
    await settle();
  });
  expect(host.innerHTML).toBe("");
  act(() => root.unmount());
});

it("refetches when its version changes", async () => {
  let items = [order(1)];
  const fetch = serve(() => items);
  const { host, root } = mount();
  await act(async () => {
    root.render(<OrdersKpis version={1} />);
    await settle();
  });
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(tiles(host)[0]).toEqual(["Orders", "1", "from 1 mail"]);

  // the same version asks nothing more
  await act(async () => {
    root.render(<OrdersKpis version={1} />);
    await settle();
  });
  expect(fetch).toHaveBeenCalledTimes(1);

  items = [order(1), order(2)];
  await act(async () => {
    root.render(<OrdersKpis version={2} />);
    await settle();
  });
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(tiles(host)[0]).toEqual(["Orders", "2", "from 2 mails"]);
  act(() => root.unmount());
});

it("counts every order on the Orders page, also when the queue is filtered", async () => {
  const fetch = serve(() => [order(1), order(2), order(3, { status: "approved" })]);
  const { host, root } = mount();
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={["/?status=approved"]}>
        <OrdersPage />
      </MemoryRouter>,
    );
    await settle();
  });
  const urls = fetch.mock.calls.map((c) => String(c[0]));
  expect(urls.some((u) => /status=approved/.test(u))).toBe(true);
  expect(urls.some((u) => /limit=500/.test(u) && !/status=/.test(u))).toBe(true);
  // the queue shows the one approved order, the strip all three
  expect(host.querySelectorAll("tbody tr")).toHaveLength(1);
  expect(tiles(host)[0]).toEqual(["Orders", "3", "from 3 mails"]);
  expect(tiles(host)[1]).toEqual(["To review", "2", "1 approved"]);
  // the strip sits before the toolbar
  const section = strip(host)!;
  const table = host.querySelector("table")!;
  expect(section.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  act(() => root.unmount());
});
