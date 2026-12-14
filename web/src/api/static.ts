import type { OrderList, OrderQuery, TableRows } from "./types";

// `sub-qperator export-static` writes each page as its API path plus ".json", and each file at its API path.
const FILES = /^\/(orders\/[^/]+\/outputs\/[^/]+|mails\/[^/]+\/(raw|attachments\/[^/]+)|profile\.yaml)$/;

/** Where the static export keeps what an API path serves. */
export function staticUrl(path: string, base = "/"): string {
  const bare = path.replace(/^\/api(?=\/)/, "").split("?")[0];
  return `${base}demo/api${bare}${FILES.test(bare) ? "" : ".json"}`;
}

const matches = (values: (string | null)[], q: string) =>
  values.some((v) => v?.toLowerCase().includes(q.toLowerCase()));

/** The server's filters, applied to the recorded order list: counts by status over the search, then one status. */
export function filterOrders(list: OrderList, query: OrderQuery): OrderList {
  const q = query.q?.trim() ?? "";
  const found = list.items.filter((o) => !q || matches([o.sender, o.subject, o.customer_code, o.customer_name, o.order_no], q));
  const counts: OrderList["counts"] = {};
  for (const o of found) counts[o.status] = (counts[o.status] ?? 0) + 1;
  const items = found.filter((o) => !query.status || o.status === query.status);
  const start = query.offset ?? 0;
  return { items: items.slice(start, query.limit ? start + query.limit : undefined), counts, total: items.length };
}

/** The server's search, applied to a table's recorded rows. */
export function filterRows(table: TableRows, q = "", limit = 50): TableRows {
  const term = q.trim();
  const hits = term ? table.rows.filter((r) => matches(Object.values(r), term)) : table.rows;
  return { ...table, rows: hits.slice(0, limit), total: hits.length };
}
