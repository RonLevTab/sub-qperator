import { api } from "../../api/client";
import { Empty } from "../../components/Empty";
import { Loader } from "../../components/Loader";
import { compact, formatInt, seconds, share, usd } from "../../lib/format";
import { useResource } from "../../lib/hooks";
import "../results/results.css";
import { figures, type Figures } from "./analytics";
import "./analytics.css";

export function AnalyticsPage() {
  return (
    <div className="page">
      <div className="card analytics">
        <AnalyticsBody />
      </div>
    </div>
  );
}

function AnalyticsBody() {
  const list = useResource(() => api.orders({ limit: 500 }), []);
  if (!list.data) return list.error ? <p className="alert">{list.error.message}</p> : <Loader text="Loading the figures" />;
  const f = figures(list.data.items ?? []);
  return (
    <>
      <header>
        <h1>Analytics</h1>
        <p className="analytics__lead">This desk's orders at a glance, worked out from the orders in the queue.</p>
      </header>
      {f.orders ? <Report f={f} /> : <Empty title="No orders yet.">Drop a mail under Orders, New order.</Empty>}
    </>
  );
}

function Report({ f }: { f: Figures }) {
  const per = (n: number, d: number) => (d ? n / d : 0);
  return (
    <>
      <div className="tiles">
        <Tile label="Orders" value={formatInt(f.orders)} note={`from ${formatInt(f.mails)} mails`} />
        <Tile label="To review" value={formatInt(f.review)} note={`${formatInt(f.approved)} approved${f.failed ? `, ${f.failed} failed` : ""}`} />
        <Tile
          label="Fields filled"
          value={share(per(f.fields.read + f.fields.habit, f.fields.total))}
          note={`${formatInt(f.fields.read + f.fields.habit)} of ${formatInt(f.fields.total)} on the orders read`}
        />
        <Tile
          label="Tokens per mail"
          value={compact(per(f.tokens, f.readings))}
          note={`${share(per(f.cached, f.tokens))} read from the cache`}
        />
        <Tile label="Time per mail" value={seconds(per(f.seconds, f.readings))} note="one Savant request reads a mail" />
        <Tile label="Cost per order" value={usd(per(f.cost, f.costed))} note={`${usd(f.cost)} in all`} />
      </div>
      <div className="analytics__row">
        <Sources f={f} />
        <Customers f={f} />
      </div>
    </>
  );
}

function Tile({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className="card tile">
      <p className="tile__label">{label}</p>
      <p className="tile__value">{value}</p>
      <p className="tile__note">{note}</p>
    </div>
  );
}

/** One bar split three ways: where each field of the orders read got its value. */
function Sources({ f }: { f: Figures }) {
  const parts = [
    { key: "read", label: "The mail, a directory or a notice", n: f.fields.read },
    { key: "habit", label: "The desk's habit (past orders)", n: f.fields.habit },
    { key: "empty", label: "Left empty", n: f.fields.empty },
  ];
  const total = Math.max(1, f.fields.total);
  return (
    <section className="card analytics__panel" aria-labelledby="sources-title">
      <h2 id="sources-title">Where the values came from</h2>
      <div className="split" role="img" aria-label={parts.map((p) => `${p.label}: ${p.n}`).join(", ")}>
        {parts
          .filter((p) => p.n > 0)
          .map((p) => (
            <span key={p.key} className={`split__part split__part--${p.key}`} style={{ flexGrow: p.n }} title={`${p.label}: ${p.n} fields, ${share(p.n / total)}`} />
          ))}
      </div>
      <ul className="split__legend">
        {parts.map((p) => (
          <li key={p.key}>
            <span className={`split__key split__part--${p.key}`} aria-hidden="true" />
            <span className="split__name">{p.label}</span>
            <span className="split__n">{formatInt(p.n)}</span>
            <span className="split__share">{share(p.n / total)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Customers({ f }: { f: Figures }) {
  const top = Math.max(1, ...f.customers.map((c) => c.orders));
  return (
    <section className="card analytics__panel" aria-labelledby="customers-title">
      <h2 id="customers-title">Orders by customer</h2>
      <ul className="hbars">
        {f.customers.map((c) => (
          <li key={c.name} className="hbars__row" title={`${c.name}: ${c.orders} orders`}>
            <span className="hbars__name">{c.name}</span>
            <span className="hbars__track">
              <span className="hbars__bar" style={{ width: `${(c.orders / top) * 100}%` }} />
            </span>
            <span className="hbars__n">{c.orders}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
