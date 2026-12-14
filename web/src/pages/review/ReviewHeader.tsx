import type { OrderDetail, Usage } from "../../api/types";
import { StatusChip } from "../../components/StatusChip";
import { compact, formatInt, seconds, share, usd } from "../../lib/format";
import { WINDOW_TOKENS } from "../../lib/savant";

export function ReviewHeader({ order }: { order: OrderDetail }) {
  const several = order.order_count > 1;
  return (
    <header className="rhead">
      <div className="rhead__line">
        <StatusChip status={order.status} reason={order.status_reason ?? order.triage?.reason} />
        <h1 className="rhead__title">
          {(several && order.mail_summary) || order.summary || order.mail.subject || "(no subject)"}
        </h1>
        {order.order_no && <span className="rhead__no">{order.order_no}</span>}
      </div>
      {several && order.label && <p className="rhead__load">{order.label}</p>}
      {order.usage && order.usage.prompt_tokens > 0 && <ReadingFact usage={order.usage} />}
      {order.usage && <p className="rhead__ai">Filled in by AI (SubQ Savant). Check each value before you approve.</p>}
      {order.rerun_note && <p className="rhead__note">Read again with the note: {order.rerun_note}</p>}
      {order.status_reason && order.status !== "not_order" && <p className="rhead__reason">{order.status_reason}</p>}
      {order.rule_alert && <p className="rhead__note rhead__alert" role="status">{order.rule_alert.message}</p>}
    </header>
  );
}

function ReadingFact({ usage: u }: { usage: Usage }) {
  return (
    <p className="rhead__fact">
      One Savant request read {u.history_rows > 0 ? <><strong>{formatInt(u.history_rows)}</strong> past orders, </> : null}
      <strong>{formatInt(u.prompt_tokens)}</strong> tokens ({share(u.cached_tokens / u.prompt_tokens)} cached) in{" "}
      {seconds(u.latency_ms / 1000)}, {usd(u.cost_usd)}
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
