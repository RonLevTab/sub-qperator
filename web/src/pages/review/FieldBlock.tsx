import { Link } from "react-router-dom";
import type { Flag, HabitCount, OrderField, Value } from "../../api/types";
import { Icon } from "../../components/Icon";
import { cx } from "../../lib/cx";
import { sameValue, type Parsed } from "../../lib/values";
import { describe, seenCode } from "./codes";
import { FieldInput } from "./FieldInput";
import type { MailTab } from "./MailPane";
import { openFlags } from "./useReviewForm";

export const fieldId = (key: string) => `f-${key}`;

interface Props {
  field: OrderField;
  value: Value;
  error?: string;
  edited: boolean;
  lit: boolean;
  readOnly: boolean;
  refDate: string;
  onChange: (parsed: Parsed) => void;
  onReset: () => void;
  onFocus: () => void;
  onBlur: () => void;
  onHover: (inside: boolean) => void;
  // Opens where the value came from; without a mail beside the form there is no source to show.
  onShow?: (tab: MailTab) => void;
  // The attachment the value was read from, when it was read from one.
  doc?: string | null;
}

export function FieldBlock(props: Props) {
  const { field, value, error, edited, lit, readOnly, refDate, onChange, onReset, onShow } = props;
  const master = sameValue(value, field.value) ? field.master : seenCode(field.table, value)?.master;
  return (
    <div
      className={cx("fb", lit && "fb--lit")}
      data-source={field.source}
      onMouseEnter={() => props.onHover(true)}
      onMouseLeave={() => props.onHover(false)}
      onFocus={props.onFocus}
      onBlur={props.onBlur}
    >
      <div className={cx("fbox", field.type === "code" && "fbox--code", readOnly && "fbox--ro", error && "fbox--bad")}>
        <label htmlFor={fieldId(field.key)} className="fbox__label">
          {field.label}
          {field.required && (
            <span className="fb__req" title="Mandatory">
              *
            </span>
          )}
        </label>
        <FieldInput id={fieldId(field.key)} field={field} value={value} refDate={refDate} readOnly={readOnly} onChange={onChange} />
        {field.hint && (
          <span className="fbox__tool fbox__info" tabIndex={0} role="note" aria-label={field.hint} data-tip={field.hint}>
            <Icon name="info" size={14} />
          </span>
        )}
      </div>
      {error && (
        <p className="fb__error" role="alert">
          {error}
        </p>
      )}
      <div className="fb__meta">
        {onShow && <SourceChip field={field} doc={props.doc} onShow={onShow} />}
        {master && <span className="fb__master">{describe(master)}</span>}
        <FlagMarks flags={openFlags(field, value)} />
        {edited && (
          <span className="fb__edited">
            Edited
            {!readOnly && (
              <button type="button" className="link" onClick={onReset}>
                Reset to Savant's value
              </button>
            )}
          </span>
        )}
      </div>
      {field.habit.length > 0 && <p className="fb__habit">{habitLine(field.habit)}</p>}
    </div>
  );
}

/** A directory by its table, in plain words: customers is the "Customer list". */
export function listName(table: string | null | undefined): string {
  if (!table) return "A list";
  const one = table.endsWith("ies") ? `${table.slice(0, -3)}y` : table.endsWith("ss") ? table : table.replace(/s$/, "");
  return `${one.charAt(0).toUpperCase()}${one.slice(1).replace(/_/g, " ")} list`;
}

/** Where a notice came from, read off its note ("Notice N23, 2026-11-17, Scheldt Forwarding, Operations <ops@...>"). */
export function noticeOrigin(note: string | null | undefined): string | null {
  const m = /^Notice N\d+,\s*(\d{4})-(\d{2})-(\d{2}),\s*(.+)$/.exec(note ?? "");
  if (!m) return null;
  const sender = m[4].replace(/\s*<[^>]*>\s*$/, "").split(",")[0].trim();
  const month = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][Number(m[2]) - 1];
  if (!month) return sender || null;
  const day = `${Number(m[3])} ${month}`;
  return sender ? `${sender}, ${day}` : day;
}

/** The sources an operator reads: this mail (or its attachment), the customer's past (approved) orders, a list,
 * a notice from an old mail. */
export function sourceLabel(field: OrderField, doc?: string | null): string {
  const cited = field.past_orders.length;
  switch (field.source) {
    case "mail":
      return doc ? `Attachment · ${doc}` : "This mail";
    case "history":
      return cited ? `Past orders · ${cited} approved` : "Past orders";
    case "directory":
      return listName(field.table);
    case "notice": {
      const origin = noticeOrigin(field.note);
      return origin ? `Notice from an old mail · ${origin}` : "Notice from an old mail";
    }
    default:
      return "Empty";
  }
}

function SourceChip({ field, doc, onShow }: { field: OrderField; doc?: string | null; onShow: (tab: MailTab) => void }) {
  const label = sourceLabel(field, doc);
  const cited = field.past_orders.length;
  const tab: MailTab | null =
    field.source === "history" && cited ? "past" : field.quote_span ? "email" : doc ? "attachments" : null;
  const title = field.note || undefined;
  const rule = field.source === "notice" ? ruleOf(field.note) : null;
  if (rule)  // a notice the desk holds: it opens with the mail that set it and its words
    return (
      <Link className="src" to={`/notices#${rule}`} title={[field.quote && `"${field.quote}"`, field.note].filter(Boolean).join("\n")}>
        {label}
      </Link>
    );
  if (!tab)
    return (
      <span className="src" title={title}>
        {label}
      </span>
    );
  return (
    <button type="button" className="src" title={title} onClick={() => onShow(tab)}>
      {label}
    </button>
  );
}

function FlagMarks({ flags }: { flags: Flag[] }) {
  const groups = [flags.filter((f) => f.level === "warn"), flags.filter((f) => f.level === "info")];
  return (
    <>
      {groups.map((list, i) => {
        if (!list.length) return null;
        const text = list.map((f) => f.message).join("\n");
        return (
          <span
            key={i}
            className={cx("flagmark", i ? "flagmark--info" : "flagmark--warn")}
            tabIndex={0}
            role="note"
            aria-label={text}
            data-tip={text}
          >
            <Icon name={i ? "info" : "alert"} size={14} />
            {list.length > 1 && list.length}
          </span>
        );
      })}
    </>
  );
}

/** The notice a value names in its note, as the notices are numbered (N7). */
export const ruleOf = (note: string | null | undefined): string | null => note?.match(/\bN\d+\b/)?.[0] ?? null;

const habitLine = (habit: HabitCount[]) => {
  const total = habit.reduce((sum, h) => sum + h.count, 0);
  return `Last ${total} of this customer: ${habit.map((h) => `${h.value} ×${h.count}`).join(", ")}`;
};
