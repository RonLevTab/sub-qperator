import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../../api/client";
import type { Rule, RulesOut } from "../../api/types";
import { Button } from "../../components/Button";
import { Empty } from "../../components/Empty";
import { Loader } from "../../components/Loader";
import { isoToDisplay } from "../../lib/dates";
import { compact, dateTime } from "../../lib/format";
import { useInterval, useResource } from "../../lib/hooks";
import { profileOnce } from "../../lib/profile";
import "./rules.css";

const STATE = { in_force: "In force", postponed: "Postponed", withdrawn: "Withdrawn" } as const;
const COVERS = { sites: "Orders at", customers: "Orders of", countries: "Customers in", all: "Every order" } as const;

export function RulesPage() {
  return (
    <div className="page">
      <div className="card rules">
        <RulesBody />
      </div>
    </div>
  );
}

function RulesBody() {
  const book = useResource(api.rules, []);
  const profile = useResource(profileOnce, []);
  const target = useLocation().hash.slice(1);
  useEffect(() => {
    if (target && book.data) document.getElementById(target)?.scrollIntoView({ block: "center" });
  }, [target, book.data]);
  useInterval(() => void book.reload(), book.data?.building ? 5000 : null);
  const rebuild = async () => book.set(await api.rebuildRules());
  if (!book.data) return book.error ? <p className="alert">{book.error.message}</p> : <Loader text="Loading the notices" />;
  const label = (key: string) => profile.data?.fields.find((f) => f.key === key)?.label ?? key;
  const current = book.data.current;
  const rules = current?.rules ?? [];
  const building = Boolean(book.data.building);
  return (
    <>
      <header className="rules__head">
        <div>
          <h1>Notices</h1>
          <p className="rules__lead">
            What the desk was told by mail. One Savant request reads every mail and writes down each notice that changes how orders
            are keyed, from which day, and what a later mail postponed or withdrew. Code checks each one against its mail; a reading
            uses the notices in force on the mail's day.
          </p>
        </div>
        <Button variant="secondary" icon="refresh" write disabled={building} onClick={() => void rebuild()}>
          {building ? "Reading the mailbox" : "Read the mailbox"}
        </Button>
      </header>
      {book.data.last_error && <p className="alert">The last build failed: {book.data.last_error}</p>}
      {current ? <Overview data={book.data} /> : null}
      {rules.length ? (
        <RuleTable rules={rules} label={label} />
      ) : (
        <Empty title={building ? "Reading the mailbox." : "No notices yet."}>
          {building
            ? "One request over the whole mailbox; this page fills in when the answer is back."
            : "Import the desk's mailbox in Settings, then read it."}
        </Empty>
      )}
    </>
  );
}

function Overview({ data }: { data: RulesOut }) {
  const book = data.current!;
  const rules = book.rules ?? [];
  const live = rules.filter((r) => r.state === "in_force" && !(r.flags ?? []).some((f) => f.level === "warn")).length;
  return (
    <div className="tiles">
      <Tile label="Notices in force" value={String(live)} note={`of ${rules.length} found`} />
      <Tile label="Mails read" value={(book.mails ?? 0).toLocaleString("en")} note="in one request" />
      <Tile label="Tokens" value={compact(book.usage?.prompt_tokens ?? 0)} note="the whole mailbox" />
      {book.finished_at && (
        <Tile label="Built" value={dateTime(book.finished_at)} note={data.stale ? "a newer notice is waiting" : undefined} small />
      )}
    </div>
  );
}

function Tile({ label, value, note, small }: { label: string; value: string; note?: string; small?: boolean }) {
  return (
    <div className="card tile">
      <p className="tile__label">{label}</p>
      <p className={small ? "tile__value tile__value--sm" : "tile__value"}>{value}</p>
      {note && <p className="tile__note">{note}</p>}
    </div>
  );
}

function RuleTable({ rules, label }: { rules: Rule[]; label: (key: string) => string }) {
  const [field, setField] = useState<string | null>(null);
  const counts = new Map<string, number>();
  for (const r of rules) counts.set(r.field, (counts.get(r.field) ?? 0) + 1);
  // A rebuild can leave the chosen field with no notice: then every notice shows again.
  const active = field && counts.has(field) ? field : null;
  const shown = active ? rules.filter((r) => r.field === active) : rules;
  const chip = (key: string | null, text: string, n: number) => (
    <button key={key ?? "all"} type="button" className="rules__chip" aria-pressed={active === key} onClick={() => setField(key)}>
      {text} <span className="rules__chipn">{n}</span>
    </button>
  );
  return (
    <>
      <div className="rules__filter" role="group" aria-label="Show notices for">
        {chip(null, "All", rules.length)}
        {[...counts].map(([key, n]) => chip(key, label(key), n))}
      </div>
      <div className="rules__scroll">
      <table className="grid rules__table">
        <colgroup>
          <col className="rules__c-id" />
          <col className="rules__c-covers" />
          <col className="rules__c-field" />
          <col className="rules__c-value" />
          <col className="rules__c-from" />
          <col className="rules__c-state" />
          <col />
        </colgroup>
        <thead>
          <tr>
            <th>Notice</th>
            <th>Covers</th>
            <th>Field</th>
            <th>Value</th>
            <th>From</th>
            <th>State</th>
            <th>Source</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((r) => (
            <RuleRow key={r.id} rule={r} label={label} />
          ))}
        </tbody>
      </table>
      </div>
    </>
  );
}

function RuleRow({ rule: r, label }: { rule: Rule; label: (key: string) => string }) {
  const warnings = (r.flags ?? []).filter((f) => f.level === "warn");
  const [head, from] = r.mail.split(" | ");
  const when = (head ?? "").replace(/^\[[^\]]+\]\s*/, "");
  return (
    <tr id={r.id} className={warnings.length || r.state !== "in_force" ? "rules__row--off" : undefined}>
      <td className="rules__id">{r.id}</td>
      <td>
        <span className="rules__kind">{COVERS[r.covers]}</span>
        <span className="rules__codes">{(r.codes ?? []).join(", ")}</span>
      </td>
      <td>{label(r.field)}</td>
      <td>
        {r.replaces && <span className="rules__old">{r.replaces}</span>}
        <span className="rules__new">{r.value}</span>
      </td>
      <td className="rules__date">
        {isoToDisplay(r.starts)}
        {r.ends && <span className="rules__until">to {isoToDisplay(r.ends)}</span>}
      </td>
      <td>
        <span className={`status rules__state rules__state--${r.state ?? "in_force"}`}>{STATE[r.state ?? "in_force"]}</span>
        {warnings.length > 0 && (
          <span className="rules__flag" title={warnings.map((f) => f.message).join("\n")}>
            not checked: {warnings.length} issue{warnings.length > 1 ? "s" : ""}
          </span>
        )}
        {r.later && <span className="rules__later">{r.later}</span>}
      </td>
      <td className="rules__source">
        <q className="rules__quote">{r.quote}</q>
        <span className="rules__from">
          {(from ?? "").replace("From: ", "")} {when ? `· ${isoToDisplay(when.slice(0, 10))}` : ""}
        </span>
      </td>
    </tr>
  );
}
