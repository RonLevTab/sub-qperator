import { describe, expect, it } from "vitest";
import { filterOrders, filterRows, staticUrl } from "./static";
import type { OrderList, OrderListItem } from "./types";

describe("staticUrl", () => {
  it("maps each collection to its snapshot", () => {
    for (const name of ["health", "orders", "profile", "tables", "connectors", "outputs", "settings", "usage", "results"]) {
      expect(staticUrl(`/api/${name}`)).toBe(`/demo/${name}.json`);
    }
  });

  it("drops the query string", () => {
    expect(staticUrl("/api/orders?status=review&q=genk&limit=100")).toBe("/demo/orders.json");
    expect(staticUrl("/api/tables/customers/rows?q=fresh&limit=20")).toBe("/demo/tables/customers.json");
  });

  it("maps one order, its outputs and its mail's attachments", () => {
    expect(staticUrl("/api/orders/o-1042")).toBe("/demo/orders/o-1042.json");
    expect(staticUrl("/api/orders/o-1042/outputs/tms-xml")).toBe("/demo/outputs/o-1042/tms-xml");
    expect(staticUrl("/api/mails/m-77/attachments/2")).toBe("/demo/mails/m-77/attachments/2");
  });

  it("maps the YAML profile and templates", () => {
    expect(staticUrl("/api/profile.yaml")).toBe("/demo/profile.yaml");
    expect(staticUrl("/api/templates/tms-order.xml.j2")).toBe("/demo/templates/tms-order.xml.j2");
  });

  it("accepts a path without the /api prefix and a base folder", () => {
    expect(staticUrl("/orders/o-1", "./")).toBe("./demo/orders/o-1.json");
    expect(staticUrl("/health", "/contextdesk/")).toBe("/contextdesk/demo/health.json");
  });

  it("has nothing for paths the demo does not record", () => {
    expect(staticUrl("/api/orders/o-1/approve")).toBeNull();
    expect(staticUrl("/api/apiary")).toBeNull();
    expect(staticUrl("/api/unknown")).toBeNull();
  });
});

const item = (id: string, status: OrderListItem["status"], subject: string): OrderListItem => ({
  id,
  order_index: 0,
  order_count: 1,
  label: null,
  status,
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
});

describe("static filters", () => {
  const list: OrderList = {
    items: [item("a", "review", "Coils to Genk"), item("b", "approved", "Pallets"), item("c", "review", "Reefer to Verona")],
    counts: { review: 2, approved: 1 },
  };

  it("filters by status and search, keeping the counts", () => {
    expect(filterOrders(list, { status: "review" }).items.map((o) => o.id)).toEqual(["a", "c"]);
    expect(filterOrders(list, { q: "VERONA" }).items.map((o) => o.id)).toEqual(["c"]);
    expect(filterOrders(list, { q: "genk" }).counts).toEqual(list.counts);
  });

  it("pages with limit and offset", () => {
    expect(filterOrders(list, { limit: 1, offset: 1 }).items.map((o) => o.id)).toEqual(["b"]);
  });

  it("searches every column of a table's rows", () => {
    const rows = [{ code: "FRESH01", city: "Rotterdam" }, { code: "NORD02", city: "Duisburg" }];
    expect(filterRows(rows, "duis")).toEqual([rows[1]]);
    expect(filterRows(rows, "", 1)).toEqual([rows[0]]);
  });
});
