// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it } from "vitest";
import type { OrderListItem } from "../../api/types";
import { OrdersTable } from "./OrdersTable";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

afterEach(() => {
  document.body.innerHTML = "";
});

const order = (id: number, over: Partial<OrderListItem> = {}): OrderListItem => ({
  id,
  order_index: 0,
  order_count: 1,
  label: null,
  status: "review",
  status_reason: null,
  received_at: "2026-12-10T10:00:00Z",
  sender: "Ann <ann@a.example>",
  subject: "Load",
  customer_code: "C1",
  customer_name: "Alpha",
  order_no: null,
  flags: 2,
  habit_fields: 3,
  filled: 8,
  total: 10,
  prompt_tokens: 12000,
  cached_tokens: 6000,
  latency_s: 20,
  cost_usd: 0.02,
  triage_reason: null,
  triage_category: null,
  started_at: "2026-12-10T10:00:01Z",
  ...over,
});

function show(items: OrderListItem[]) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() =>
    root.render(
      <MemoryRouter>
        <OrdersTable items={items} fresh={[]} />
      </MemoryRouter>,
    ),
  );
  return { host, root };
}

it("has the columns Received, From, Subject, Customer, Status, Fields and Flags only", () => {
  const { host, root } = show([order(1)]);
  const heads = [...host.querySelectorAll("thead th")].map((th) => th.textContent);
  expect(heads).toEqual(["Received", "From", "Subject", "Customer", "Status", "Fields", "Flags"]);
  const row = host.querySelector("tbody tr")!;
  expect(row.querySelectorAll("td")).toHaveLength(7);
  expect(row.textContent).toContain("8/10");
  expect(row.querySelector(".flagcount")?.textContent).toBe("2");
  // no tokens, time or cost in the row any more
  expect(row.textContent).not.toMatch(/\$|12k|20s|50%/i);
  act(() => root.unmount());
});

it("spans a row being read over the Fields and Flags cells", () => {
  const { host, root } = show([order(1, { status: "running" }), order(2, { status: "queued" })]);
  for (const row of host.querySelectorAll("tbody tr")) {
    const cells = [...row.querySelectorAll("td")];
    const span = cells.reduce((n, td) => n + td.colSpan, 0);
    expect(span).toBe(7);
    expect(row.querySelector(".orow__reading")?.getAttribute("colspan")).toBe("2");
  }
  act(() => root.unmount());
});
