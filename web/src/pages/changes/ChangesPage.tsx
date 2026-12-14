import { api } from "../../api/client";
import { useHealth } from "../../app/health";
import type { Change, ChangeReport, ChangesOut } from "../../api/types";
import { Button } from "../../components/Button";
import { Empty } from "../../components/Empty";
import { Loader } from "../../components/Loader";
import { isoToDisplay } from "../../lib/dates";
import { compact, dateTime } from "../../lib/format";
import { useInterval, useResource } from "../../lib/hooks";
import { profileOnce } from "../../lib/profile";
import "./changes.css";

export function ChangesPage() {
  return (
    <div className="page">
      <div className="card changes">
        <ChangesBody />
      </div>
    </div>
  );
}

function ChangesBody() {
  const report = useResource(api.changes, []);
  const profile = useResource(profileOnce, []);
  const live = useHealth()?.llm === "live";
  useInterval(() => void report.reload(), report.data?.running ? 5000 : null);
  const ask = async () => report.set(await api.askChanges());
  if (!report.data) return report.error ? <p className="alert">{report.error.message}</p> : <Loader text="Loading what changed" />;
  const label = (key: string) => profile.data?.fields.find((f) => f.key === key)?.label ?? key;
  const reports = report.data.reports ?? [];
  const running = Boolean(report.data.running);
  return (
    <>
      <header className="changes__head">
        <div>
          <h1>What changed</h1>
          <p className="changes__lead">
            Where this desk changed how it keys a field for a customer: one Savant request per field, over every past order at
            once. Each change names the last order before it and the first after, and code checks both.
          </p>
        </div>
        <Button
          variant="secondary"
          icon="refresh"
          write
          disabled={running || !live}
          title={live ? undefined : "Needs your SubQ key in .env"}
          onClick={() => void ask()}
        >
          {running ? "Asking the desk" : "Ask the desk"}
        </Button>
      </header>
      {reports.length ? <Overview data={report.data} reports={reports} /> : null}
      {reports.length ? (
        reports.map((r) => <FieldChanges key={r.field} report={r} label={label(r.field)} />)
      ) : (
        <Empty title={running ? "Asking the desk." : "Not asked yet."}>
          {running
            ? "Each field takes a few minutes; this page fills in when the answers are back."
            : live
              ? "Ask the desk to read its whole history."
              : "Asking the desk needs your SubQ key: put it in .env and restart SUB-Qperator (see the README)."}
        </Empty>
      )}
    </>
  );
}

function Overview({ data, reports }: { data: ChangesOut; reports: ChangeReport[] }) {
  const found = reports.reduce((n, r) => n + (r.changes ?? []).length, 0);
  const tokens = reports.map((r) => r.usage?.prompt_tokens ?? 0);
  const perAsk = tokens.length ? Math.max(...tokens) : 0;
  return (
    <div className="tiles">
      <Tile label="Changes found" value={String(found)} note={`over ${reports.length} fields`} />
      <Tile label="Past orders read" value={(data.orders ?? 0).toLocaleString("en")} note="in every request" />
      <Tile label="Tokens a request" value={compact(perAsk)} note="the whole history, one request" />
      {data.at && <Tile label="Asked" value={dateTime(data.at)} />}
    </div>
  );
}

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="card tile">
      <p className="tile__label">{label}</p>
      <p className="tile__value">{value}</p>
      {note && <p className="tile__note">{note}</p>}
    </div>
  );
}

function FieldChanges({ report, label }: { report: ChangeReport; label: string }) {
  const changes = report.changes ?? [];
  return (
    <section className="card changes__field">
      <h2>
        {label} <span className="changes__count">{report.error ? "not answered" : `${changes.length} changed`}</span>
      </h2>
      {report.error ? (
        <p className="alert">{report.error}</p>
      ) : changes.length ? (
        <div className="changes__scroll">
          <table className="grid">
            <thead>
              <tr>
                <th>Customer</th>
                <th>What</th>
                <th>Before</th>
                <th>After</th>
                <th>Since</th>
                <th>Orders</th>
              </tr>
            </thead>
            <tbody>
              {changes.map((c, i) => (
                <ChangeRow key={i} change={c} />
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="changes__none">No lasting change found.</p>
      )}
    </section>
  );
}

function ChangeRow({ change: c }: { change: Change }) {
  const flags = c.flags ?? [];
  return (
    <tr className={flags.length ? "changes__row--flagged" : undefined}>
      <td>
        <span className="changes__name">{c.customer_name || c.customer_code}</span>
        {c.customer_name && <span className="changes__code">{c.customer_code}</span>}
      </td>
      <td>{c.scope}</td>
      <td className="changes__old">{c.old}</td>
      <td className="changes__new">{c.new}</td>
      <td className="num">{isoToDisplay(c.since)}</td>
      <td className="changes__orders" title={flags.map((f) => f.message).join("\n") || undefined}>
        {c.last_old_order} <span className="changes__then">then</span> {c.first_new_order}
        {flags.length > 0 && <span className="changes__flag">checked: {flags.length} issue{flags.length > 1 ? "s" : ""}</span>}
      </td>
    </tr>
  );
}
