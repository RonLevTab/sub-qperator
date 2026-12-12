import type { OrderList, OrderQuery, Row } from "./types";

type Route = [RegExp, (m: RegExpMatchArray) => string];

const ROUTES: Route[] = [
  [/^\/orders\/([^/]+)\/outputs\/([^/]+)$/, (m) => `outputs/${m[1]}/${m[2]}`],
  [/^\/mails\/([^/]+)\/attachments\/([^/]+)$/, (m) => `mails/${m[1]}/attachments/${m[2]}`],
  [/^\/orders\/([^/]+)$/, (m) => `orders/${m[1]}.json`],
  [/^\/tables\/([^/]+)\/rows$/, (m) => `tables/${m[1]}.json`],
  [/^\/templates\/([^/]+)$/, (m) => `templates/${m[1]}`],
  [/^\/profile\.yaml$/, () => "profile.yaml"],
  [/^\/(health|orders|profile|tables|connectors|outputs|settings|usage|results)$/, (m) => `${m[1]}.json`],
];

/** The demo snapshot that stands in for an API path, or null when there is none. */
export function staticUrl(path: string, base = "/"): string | null {
  const bare = path.replace(/^\/api(?=\/)/, "").split("?")[0];
  for (const [pattern, to] of ROUTES) {
    const m = bare.match(pattern);
    if (m) return `${base}demo/${to(m)}`;
  }
  return null;
}

const matches = (values: (string | null)[], q: string) =>
  values.some((v) => v?.toLowerCase().includes(q.toLowerCase()));

/** The server's filters, applied to the recorded order list. */
export function filterOrders(list: OrderList, query: OrderQuery): OrderList {
  const q = query.q?.trim() ?? "";
  const items = list.items.filter(
    (o) =>
      (!query.status || o.status === query.status) &&
      (!q || matches([o.sender, o.subject, o.customer_code, o.customer_name, o.order_no], q)),
  );
  const start = query.offset ?? 0;
  return { items: items.slice(start, query.limit ? start + query.limit : undefined), counts: list.counts };
}

export function filterRows(rows: Row[], q = "", limit = 50): Row[] {
  const term = q.trim();
  const hits = term ? rows.filter((r) => matches(Object.values(r).map((v) => (v == null ? null : String(v))), term)) : rows;
  return hits.slice(0, limit);
}
