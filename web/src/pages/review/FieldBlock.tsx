import { Link } from "react-router-dom";
import type { Flag, HabitCount, OrderField, Value } from "../../api/types";
import { Icon } from "../../components/Icon";
import { cx } from "../../lib/cx";
import { plural } from "../../lib/format";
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
        {onShow && <SourceChip field={field} onShow={onShow} />}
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

function SourceChip({ field, onShow }: { field: OrderField; onShow: (tab: MailTab) => void }) {
  const cited = field.past_orders.length;
  const label = {
    mail: "Mail",
    directory: "Directory",
    empty: "Empty",
    notice: "Notice",
    history: cited ? `History · ${plural(cited, "order")}` : "History",
  }[field.source];
  const tab: MailTab | null = field.source === "history" && cited ? "past" : field.quote_span ? "email" : null;
  const title = field.note || undefined;
  const rule = field.source === "notice" ? ruleOf(field.note) : null;
  if (rule)  // a notice the desk holds: it opens with the mail that set it and its words
    return (
      <Link className="src" to={`/notices#${rule}`} title={[field.quote && `"${field.quote}"`, field.note].filter(Boolean).join("\n")}>
        {label} · {rule}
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
