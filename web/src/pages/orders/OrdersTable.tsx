import type { KeyboardEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { OrderListItem } from "../../api/types";
import { useHealth } from "../../app/health";
import { Icon } from "../../components/Icon";
import { StatusChip } from "../../components/StatusChip";
import { cx } from "../../lib/cx";
import { clock, compact, received, seconds, senderName, share, usd } from "../../lib/format";
import { useNow } from "../../lib/hooks";

const reading = (o: OrderListItem) => o.status === "queued" || o.status === "running";

export function OrdersTable({ items, fresh }: { items: OrderListItem[]; fresh: string[] }) {
  const deskTokens = useHealth()?.desk.est_tokens;
  const now = useNow(items.some(reading) ? 1000 : null);
  const step = (e: KeyboardEvent<HTMLTableSectionElement>) => {
    const sibling = { ArrowDown: "nextElementSibling", ArrowUp: "previousElementSibling" }[e.key] as
      | "nextElementSibling"
      | "previousElementSibling"
      | undefined;
    const row = sibling && (e.target as HTMLElement).closest("tr")?.[sibling];
    if (!row) return;
    e.preventDefault();
    row.querySelector<HTMLElement>("a")?.focus();
  };
  return (
    <table className="otable">
      <thead>
        <tr>
          <th scope="col">Received</th>
          <th scope="col">From</th>
          <th scope="col">Subject</th>
          <th scope="col">Customer</th>
          <th scope="col">Status</th>
          <th scope="col" className="num">Fields</th>
          <th scope="col" className="num" title="Fields filled from the desk's habit">
            Habit
          </th>
          <th scope="col" className="num">Flags</th>
          <th scope="col" className="num" title="Prompt tokens, and the share read from the cache">
            Tokens
          </th>
          <th scope="col" className="num">Time</th>
          <th scope="col" className="num">Cost</th>
        </tr>
      </thead>
      <tbody onKeyDown={step}>
        {items.map((o) => (
          <OrderRow key={o.id} order={o} fresh={fresh.includes(o.id)} now={now} deskTokens={deskTokens} />
        ))}
      </tbody>
    </table>
  );
}

interface RowProps {
  order: OrderListItem;
  fresh: boolean;
  now: number;
  deskTokens?: number;
}

function OrderRow({ order: o, fresh, now, deskTokens }: RowProps) {
  const navigate = useNavigate();
  const href = `/orders/${encodeURIComponent(o.id)}`;
  return (
    <tr className={cx("orow", `orow--${o.status}`, fresh && "orow--fresh")} onClick={() => navigate(href)}>
      <td className="num faint">{received(o.received_at)}</td>
      <td className="orow__clip" title={o.sender}>
        {senderName(o.sender)}
      </td>
      <td className="orow__subject">
        <Link to={href} onClick={(e) => e.stopPropagation()}>
          {o.subject || "(no subject)"}
        </Link>
        {o.order_count > 1 && (
          <small>
            {o.order_index + 1} of {o.order_count}
            {o.label && ` · ${o.label}`}
          </small>
        )}
      </td>
      <td className="orow__clip" title={o.customer_code ?? undefined}>
        {o.customer_name ?? o.customer_code}
      </td>
      <td>
        <StatusChip status={o.status} reason={o.triage_reason} />
      </td>
      {reading(o) ? <ReadingCell order={o} now={now} deskTokens={deskTokens} /> : <Metrics order={o} />}
    </tr>
  );
}

function ReadingCell({ order, now, deskTokens }: Omit<RowProps, "fresh">) {
  const since = Date.parse(order.started_at ?? order.received_at);
  const text =
    order.status === "queued"
      ? "Waiting for Savant"
      : `Savant is reading ${deskTokens ? `${compact(deskTokens)} tokens` : "the whole desk"}`;
  return (
    <td colSpan={6} className="orow__reading">
      {text}
      <span className="num faint">{clock(now - since)}</span>
    </td>
  );
}

function Metrics({ order: o }: { order: OrderListItem }) {
  const read = o.status !== "not_order";
  return (
    <>
      <td className="num">
        {read && (
          <span className="orow__fields">
            <FillMeter filled={o.filled} habit={o.habit_fields} total={o.total} />
            {o.filled}/{o.total}
          </span>
        )}
      </td>
      <td className="num">{read && o.habit_fields}</td>
      <td className="num">
        {o.flags > 0 && (
          <span className="flagcount" title={`${o.flags} open flags`}>
            <Icon name="alert" size={12} />
            {o.flags}
          </span>
        )}
      </td>
      <td className="num">
        {o.prompt_tokens != null && (
          <>
            {compact(o.prompt_tokens)}
            {o.prompt_tokens > 0 && <span className="faint"> {share((o.cached_tokens ?? 0) / o.prompt_tokens)}</span>}
          </>
        )}
      </td>
      <td className="num">{o.latency_s != null && seconds(o.latency_s)}</td>
      <td className="num">{o.cost_usd != null && usd(o.cost_usd)}</td>
    </>
  );
}

function FillMeter({ filled, habit, total }: { filled: number; habit: number; total: number }) {
  const width = (n: number) => `${total ? (Math.max(0, n) / total) * 100 : 0}%`;
  return (
    <span className="meter" title={`${filled} of ${total} filled, ${habit} from the desk's habit`}>
      <span className="meter__read" style={{ width: width(filled - habit) }} />
      <span className="meter__habit" style={{ width: width(habit) }} />
    </span>
  );
}
