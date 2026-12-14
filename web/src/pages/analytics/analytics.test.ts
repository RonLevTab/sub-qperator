import { describe, expect, it } from "vitest";
import type { OrderListItem } from "../../api/types";
import { figures } from "./analytics";

let next = 1;
const order = (over: Partial<OrderListItem> = {}): OrderListItem => ({
  id: next++,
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
  flags: 0,
  habit_fields: 0,
  filled: 0,
  total: 0,
  prompt_tokens: null,
  cached_tokens: null,
  latency_s: null,
  cost_usd: null,
  triage_reason: null,
  triage_category: null,
  started_at: null,
  ...over,
});

describe("figures", () => {
  it("leaves mails that are not an order out of the orders, and counts each status", () => {
    const f = figures([
      order({ status: "review" }),
      order({ status: "review", subject: "b" }),
      order({ status: "approved", subject: "c" }),
      order({ status: "failed", subject: "d" }),
      order({ status: "held", subject: "e" }),
      order({ status: "running", subject: "f" }),
      order({ status: "not_order", subject: "g" }),
    ]);
    expect(f.orders).toBe(6);
    expect(f.review).toBe(2);
    expect(f.approved).toBe(1);
    expect(f.failed).toBe(2);
  });

  it("sums the fields over review and approved orders only", () => {
    const f = figures([
      order({ status: "review", filled: 10, habit_fields: 4, total: 12 }),
      order({ status: "approved", subject: "b", filled: 8, habit_fields: 1, total: 10 }),
      order({ status: "failed", subject: "c", filled: 5, habit_fields: 5, total: 50 }),
      order({ status: "running", subject: "d", filled: 3, habit_fields: 1, total: 20 }),
      order({ status: "not_order", subject: "e", filled: 7, habit_fields: 2, total: 9 }),
    ]);
    expect(f.fields).toEqual({ read: 13, habit: 5, empty: 4, total: 22 });
  });

  it("counts tokens, cache and time once per mail, and cost per order", () => {
    const mailA = { received_at: "2026-12-10T10:00:00Z", sender: "Ann <ann@a.example>", subject: "Two loads" };
    const reading = { prompt_tokens: 1000, cached_tokens: 600, latency_s: 30 };
    const f = figures([
      order({ ...mailA, ...reading, order_index: 0, order_count: 2, cost_usd: 0.5 }),
      order({ ...mailA, ...reading, order_index: 1, order_count: 2, cost_usd: 0.25 }),
      order({ subject: "One load", prompt_tokens: 200, cached_tokens: 0, latency_s: 10, cost_usd: 0.1 }),
      order({ subject: "Not read yet", status: "queued" }),
    ]);
    expect(f.readings).toBe(2);
    expect(f.tokens).toBe(1200);
    expect(f.cached).toBe(600);
    expect(f.seconds).toBe(40);
    expect(f.cost).toBeCloseTo(0.85);
    expect(f.costed).toBe(3);
    expect(f.mails).toBe(3);
  });

  it("tells mails apart by received time, sender and subject", () => {
    const f = figures([
      order({ prompt_tokens: 100 }),
      order({ prompt_tokens: 100, received_at: "2026-12-11T10:00:00Z" }),
      order({ prompt_tokens: 100, sender: "Bob <bob@b.example>" }),
      order({ prompt_tokens: 100, subject: "Other" }),
    ]);
    expect(f.mails).toBe(4);
    expect(f.readings).toBe(4);
    expect(f.tokens).toBe(400);
  });

  it("ranks customers by orders then name, at most eight, by name or else code", () => {
    const items = [
      ...["Delta", "Delta", "Delta"].map((n) => order({ customer_name: n })),
      ...["Bravo", "Bravo", "Alpha", "Alpha"].map((n) => order({ customer_name: n })),
      order({ customer_name: null, customer_code: "CODE9" }),
      order({ customer_name: null, customer_code: null }),
      order({ customer_name: "Ignored", status: "not_order" }),
      ...["E", "F", "G", "H", "I", "J"].map((n) => order({ customer_name: n })),
    ];
    const f = figures(items);
    expect(f.customers).toEqual([
      { name: "Delta", orders: 3 },
      { name: "Alpha", orders: 2 },
      { name: "Bravo", orders: 2 },
      { name: "CODE9", orders: 1 },
      { name: "E", orders: 1 },
      { name: "F", orders: 1 },
      { name: "G", orders: 1 },
      { name: "H", orders: 1 },
    ]);
  });

  it("gives zeros for an empty list", () => {
    const f = figures([]);
    expect(f).toMatchObject({ orders: 0, mails: 0, review: 0, readings: 0, tokens: 0, cost: 0, customers: [] });
    expect(f.fields).toEqual({ read: 0, habit: 0, empty: 0, total: 0 });
  });
});
