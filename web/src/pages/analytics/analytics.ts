import type { OrderListItem } from "../../api/types";

export interface Figures {
  orders: number;
  mails: number;
  review: number;
  approved: number;
  failed: number;
  /** Fields over the orders Savant has read: from the mail, a directory or a notice; from the desk's habit; left empty. */
  fields: { read: number; habit: number; empty: number; total: number };
  readings: number;
  tokens: number;
  cached: number;
  seconds: number;
  cost: number;
  costed: number;
  customers: { name: string; orders: number }[];
}

const mailOf = (o: OrderListItem) => `${o.received_at}|${o.sender}|${o.subject}`;

const READ = new Set<OrderListItem["status"]>(["review", "approved"]);

/** The desk's figures, worked out from the orders list alone: no request of its own. */
export function figures(items: OrderListItem[]): Figures {
  const orders = items.filter((o) => o.status !== "not_order");
  const read = orders.filter((o) => READ.has(o.status));
  const sum = (list: OrderListItem[], pick: (o: OrderListItem) => number | null | undefined) =>
    list.reduce((n, o) => n + (pick(o) ?? 0), 0);
  // One reading answers every order of a mail, and each of them carries its tokens and time: count each mail once.
  const timed = [...new Map(orders.filter((o) => o.prompt_tokens != null).map((o) => [mailOf(o), o])).values()];
  const costed = orders.filter((o) => o.cost_usd != null);
  const filled = sum(read, (o) => o.filled);
  const habit = sum(read, (o) => o.habit_fields);
  const total = sum(read, (o) => o.total);
  const byCustomer = new Map<string, number>();
  for (const o of orders) {
    const name = o.customer_name ?? o.customer_code;
    if (name) byCustomer.set(name, (byCustomer.get(name) ?? 0) + 1);
  }
  return {
    orders: orders.length,
    mails: new Set(items.map(mailOf)).size,
    review: orders.filter((o) => o.status === "review").length,
    approved: orders.filter((o) => o.status === "approved").length,
    failed: orders.filter((o) => o.status === "failed" || o.status === "held").length,
    fields: { read: filled - habit, habit, empty: total - filled, total },
    readings: timed.length,
    tokens: sum(timed, (o) => o.prompt_tokens),
    cached: sum(timed, (o) => o.cached_tokens),
    seconds: sum(timed, (o) => o.latency_s),
    cost: sum(costed, (o) => o.cost_usd),
    costed: costed.length,
    customers: [...byCustomer]
      .map(([name, n]) => ({ name, orders: n }))
      .sort((a, b) => b.orders - a.orders || a.name.localeCompare(b.name))
      .slice(0, 8),
  };
}
