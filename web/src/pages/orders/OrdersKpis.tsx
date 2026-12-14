import { api } from "../../api/client";
import { compact, formatInt, plural, seconds, share, usd } from "../../lib/format";
import { useResource } from "../../lib/hooks";
import { figures } from "./kpis";

/** The desk's figures over every order, above the queue; it refetches whenever the queue does. */
export function OrdersKpis({ version }: { version: unknown }) {
  const all = useResource(() => api.orders({ limit: 500 }), [version], { keep: true });
  if (!all.data) return null;
  const f = figures(all.data.items ?? []);
  if (!f.orders) return null;
  const per = (n: number, d: number) => (d ? n / d : 0);
  const filled = f.fields.read + f.fields.habit;
  const tiles: [string, string, string][] = [
    ["Orders", formatInt(f.orders), `from ${plural(f.mails, "mail")}`],
    ["To review", formatInt(f.review), `${formatInt(f.approved)} approved${f.failed ? `, ${f.failed} failed` : ""}`],
    ["Fields filled", share(per(filled, f.fields.total)), `${share(per(f.fields.habit, f.fields.total))} from the desk's habit`],
    ["Tokens per mail", compact(per(f.tokens, f.readings)), `${share(per(f.cached, f.tokens))} from the cache`],
    ["Time per mail", seconds(per(f.seconds, f.readings)), "one Savant request"],
    ["Cost per order", usd(per(f.cost, f.costed)), `${usd(f.cost)} in all`],
  ];
  return (
    <section className="kpis" aria-label="This desk at a glance">
      {tiles.map(([label, value, note]) => (
        <div key={label} className="card kpi">
          <p className="kpi__label">{label}</p>
          <p className="kpi__value">{value}</p>
          <p className="kpi__note">{note}</p>
        </div>
      ))}
    </section>
  );
}
