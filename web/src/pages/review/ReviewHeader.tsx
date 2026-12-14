import type { OrderDetail, OrderField, Source, Usage } from "../../api/types";
import { StatusChip } from "../../components/StatusChip";
import { compact, formatInt, seconds, share, usd } from "../../lib/format";
import { WINDOW_TOKENS } from "../../lib/savant";
import { isEmpty } from "../../lib/values";
import { openFlags } from "./useReviewForm";

/** The order's marking: its reference stencilled large, the route beside it, then the figures of the reading. */
export function ReviewHeader({ order }: { order: OrderDetail }) {
  const several = order.order_count > 1;
  const title = (several && order.mail_summary) || order.summary || order.mail.subject || "(no subject)";
  const [mark, route] = marking(title);
  return (
    <header className="rhead">
      <div className="rhead__mark">
        <div className="rhead__line">
          <StatusChip status={order.status} reason={order.status_reason ?? order.triage?.reason} />
          {order.order_no && <span className="rhead__no">{order.order_no}</span>}
        </div>
        <h1 className="rhead__title">
          {mark ? (
            <>
              <span className="rhead__stencil">{mark}</span> <span className="rhead__route">{route}</span>
            </>
          ) : (
            title
          )}
        </h1>
        {several && order.label && <p className="rhead__load">{order.label}</p>}
        {order.usage && <p className="rhead__ai">Filled in by AI (SubQ Savant). Check each value before you approve.</p>}
      </div>
      {(order.fields ?? []).length > 0 && <Figures fields={order.fields} usage={order.usage} />}
      {order.rerun_note && <p className="rhead__note">Read again with the note: {order.rerun_note}</p>}
      {order.status_reason && order.status !== "not_order" && <p className="rhead__reason">{order.status_reason}</p>}
      {order.rule_alert && <p className="rhead__note rhead__alert" role="status">{order.rule_alert.message}</p>}
    </header>
  );
}

/** A title that opens with a reference ("TR840686 Birmingham -> Hanover") is marked with it; any other stays whole. */
export function marking(title: string): [string, string] | [null, null] {
  const m = /^(\S*\d\S*)\s+(.+)$/.exec(title.trim());
  return m && m[1].length <= 18 ? [m[1], m[2]] : [null, null];
}

const SOURCES: { key: Source; label: string }[] = [
  { key: "mail", label: "This mail" },
  { key: "history", label: "Past orders" },
  { key: "directory", label: "Lists" },
  { key: "notice", label: "Notice" },
];

/** How much of the order is filled, from where, and how many values carry a flag to check. */
export function tally(fields: OrderField[]) {
  const filled = fields.filter((f) => !isEmpty(f.value));
  const by = Object.fromEntries(SOURCES.map((s) => [s.key, filled.filter((f) => f.source === s.key).length])) as Record<Source, number>;
  const check = fields.filter((f) => openFlags(f, f.value).some((x) => x.level === "warn")).length;
  return { total: fields.length, filled: filled.length, by, check };
}

function Figures({ fields, usage }: { fields: OrderField[]; usage?: Usage | null }) {
  const t = tally(fields);
  const empty = t.total - t.filled;
  return (
    <div className="figs">
      <dl className="figs__row">
        <div>
          <dt className="engraved">Filled</dt>
          <dd className="figs__big">
            {t.filled} / {t.total}
          </dd>
        </div>
        <div>
          <dt className="engraved">To check</dt>
          <dd className={t.check ? "figs__big figs__big--flag" : "figs__big"}>
            {t.check ? `${t.check} ${t.check === 1 ? "flag" : "flags"}` : "None"}
          </dd>
        </div>
        {usage && usage.latency_ms > 0 && (
          <div>
            <dt className="engraved">Read in</dt>
            <dd className="figs__big">{seconds(usage.latency_ms / 1000)}</dd>
          </div>
        )}
      </dl>
      <div
        className="figs__bar"
        role="img"
        aria-label={`${SOURCES.map((s) => `${s.label} ${t.by[s.key]}`).join(", ")}, empty ${empty}`}
      >
        {SOURCES.map((s) => t.by[s.key] > 0 && <span key={s.key} data-source={s.key} style={{ flexGrow: t.by[s.key] }} />)}
        {empty > 0 && <span data-source="empty" style={{ flexGrow: empty }} />}
      </div>
      <p className="figs__legend">
        {SOURCES.map((s) => (
          <span key={s.key} data-source={s.key}>
            {s.label} {t.by[s.key]}
          </span>
        ))}
        <span data-source="empty">Empty {empty}</span>
      </p>
      {usage && usage.prompt_tokens > 0 && <ReadingFact usage={usage} />}
    </div>
  );
}

function ReadingFact({ usage: u }: { usage: Usage }) {
  return (
    <p className="rhead__fact">
      One Savant request read {u.history_rows > 0 ? <><strong>{formatInt(u.history_rows)}</strong> past orders, </> : null}
      <strong>{formatInt(u.prompt_tokens)}</strong> tokens ({share(u.cached_tokens / u.prompt_tokens)} cached), {usd(u.cost_usd)}
      <span
        className="wmeter"
        role="img"
        aria-label={`${compact(u.prompt_tokens)} of Savant's ${compact(WINDOW_TOKENS)}-token window`}
        title={`${compact(u.prompt_tokens)} of Savant's ${compact(WINDOW_TOKENS)}-token window`}
      >
        <span style={{ width: `${Math.min(100, (u.prompt_tokens / WINDOW_TOKENS) * 100)}%` }} />
      </span>
    </p>
  );
}
