import { describe, expect, it } from "vitest";
import { filterOrders, filterRows, staticUrl } from "./static";
import type { OrderList, OrderListItem, TableRows } from "./types";

describe("staticUrl", () => {
  it("finds a page where the export writes it, its API path plus .json", () => {
    expect(staticUrl("/api/health")).toBe("/demo/api/health.json");
    expect(staticUrl("/api/orders/1042")).toBe("/demo/api/orders/1042.json");
    expect(staticUrl("/api/orders?status=review&q=genk&limit=100")).toBe("/demo/api/orders.json");
    expect(staticUrl("/api/tables/customers/rows?q=fresh&limit=20")).toBe("/demo/api/tables/customers/rows.json");
    expect(staticUrl("/api/templates/tms-order.xml.j2")).toBe("/demo/api/templates/tms-order.xml.j2.json");
  });

  it("finds a file at its API path", () => {
    expect(staticUrl("/api/orders/1042/outputs/tms-xml")).toBe("/demo/api/orders/1042/outputs/tms-xml");
    expect(staticUrl("/api/mails/m-77/attachments/2")).toBe("/demo/api/mails/m-77/attachments/2");
    expect(staticUrl("/api/mails/m-77/raw")).toBe("/demo/api/mails/m-77/raw");
    expect(staticUrl("/api/profile.yaml")).toBe("/demo/api/profile.yaml");
  });

  it("accepts a path without the /api prefix and a base folder", () => {
    expect(staticUrl("/orders/1", "./")).toBe("./demo/api/orders/1.json");
    expect(staticUrl("/health", "/sub-qperator/")).toBe("/sub-qperator/demo/api/health.json");
  });
});

const item = (id: number, status: OrderListItem["status"], subject: string): OrderListItem => ({
  id,
  order_index: 0,
  order_count: 1,
  label: null,
  status,
  status_reason: null,
  subject,
  received_at: "2026-12-08T09:00:00Z",
  sender: "ops@example.com",
  customer_code: null,
  customer_name: null,
  order_no: null,
  flags: 0,
  habit_fields: 0,
  filled: 0,
  total: 21,
  prompt_tokens: null,
  cached_tokens: null,
  latency_s: null,
  cost_usd: null,
  triage_reason: null,
  triage_category: null,
  started_at: null,
});

describe("static filters", () => {
  const list: OrderList = {
    items: [item(1, "review", "Coils to Genk"), item(2, "approved", "Pallets"), item(3, "review", "Reefer to Verona")],
    counts: { review: 2, approved: 1 },
    total: 3,
  };

  it("counts by status over the search and totals the status asked for, as the server does", () => {
    const review = filterOrders(list, { status: "review" });
    expect(review.items.map((o) => o.id)).toEqual([1, 3]);
    expect([review.total, review.counts]).toEqual([2, { review: 2, approved: 1 }]);
    expect(filterOrders(list, { q: "VERONA" }).items.map((o) => o.id)).toEqual([3]);
    expect(filterOrders(list, { q: "genk" }).counts).toEqual({ review: 1 });
  });

  it("pages with limit and offset", () => {
    expect(filterOrders(list, { limit: 1, offset: 1 }).items.map((o) => o.id)).toEqual([2]);
  });

  it("searches every column of a table's rows and counts the matches", () => {
    const table: TableRows = {
      name: "customers",
      columns: ["code", "city"],
      rows: [{ code: "FRESH01", city: "Rotterdam" }, { code: "NORD02", city: "Duisburg" }],
      total: 2,
    };
    expect(filterRows(table, "duis")).toEqual({ ...table, rows: [table.rows[1]], total: 1 });
    expect(filterRows(table, "", 1)).toEqual({ ...table, rows: [table.rows[0]], total: 2 });
  });
});
