import { useEffect, useRef, useState } from "react";
import type { OrderField, Value } from "../../api/types";
import { Icon } from "../../components/Icon";
import { cx } from "../../lib/cx";
import { useDebounced } from "../../lib/hooks";
import { PLACEHOLDER, fromText, toText, type Parsed } from "../../lib/values";
import { searchCodes, type CodeRow } from "./codes";

export interface InputProps {
  id: string;
  field: OrderField;
  value: Value;
  refDate: string;
  readOnly: boolean;
  onChange: (parsed: Parsed) => void;
}

export function FieldInput(props: InputProps) {
  switch (props.field.type) {
    case "enum":
      return <EnumSelect {...props} />;
    case "code":
      return <CodeInput {...props} />;
    case "date":
      return <DateInput {...props} />;
    default:
      return <TypedInput {...props} />;
  }
}

/** Text in, a typed value out: the box keeps what is typed and shows the clean form once left. */
function TypedInput({ id, field, value, refDate, readOnly, onChange }: InputProps) {
  const [text, setText] = useState(() => toText(field.type, value));
  const editing = useRef(false);
  useEffect(() => {
    if (!editing.current) setText(toText(field.type, value));
  }, [field.type, value]);
  const numeric = field.type === "integer" || field.type === "weight" || field.type === "decimal";
  return (
    <input
      id={id}
      className={cx("fbox__input", numeric && "fbox__input--num")}
      value={text}
      readOnly={readOnly}
      inputMode={numeric ? "decimal" : undefined}
      placeholder={PLACEHOLDER[field.type]}
      autoComplete="off"
      spellCheck={false}
      onFocus={() => (editing.current = true)}
      onBlur={() => {
        editing.current = false;
        const parsed = fromText(field.type, text, refDate);
        if ("value" in parsed) setText(toText(field.type, parsed.value));
      }}
      onChange={(e) => {
        setText(e.target.value);
        onChange(fromText(field.type, e.target.value, refDate));
      }}
    />
  );
}

function DateInput(props: InputProps) {
  const picker = useRef<HTMLInputElement>(null);
  return (
    <>
      <TypedInput {...props} />
      {!props.readOnly && (
        <>
          <button
            type="button"
            className="fbox__tool"
            tabIndex={-1}
            aria-label="Pick a date"
            onClick={() => picker.current?.showPicker()}
          >
            <Icon name="calendar" size={15} />
          </button>
          <input
            ref={picker}
            type="date"
            className="fbox__native"
            tabIndex={-1}
            aria-hidden="true"
            value={typeof props.value === "string" ? props.value : ""}
            onChange={(e) => props.onChange({ value: e.target.value || null })}
          />
        </>
      )}
    </>
  );
}

function EnumSelect({ id, field, value, readOnly, onChange }: InputProps) {
  const current = value === null ? "" : String(value);
  const options = current && !field.values.includes(current) ? [...field.values, current] : field.values;
  return (
    <>
      <select
        id={id}
        className="fbox__input fbox__select"
        value={current}
        disabled={readOnly}
        onChange={(e) => onChange({ value: e.target.value || null })}
      >
        <option value="" />
        {options.map((v) => (
          <option key={v} value={v}>
            {v}
          </option>
        ))}
      </select>
      {!readOnly && (
        <span className="fbox__tool fbox__chevron" aria-hidden="true">
          <Icon name="chevronDown" size={14} />
        </span>
      )}
    </>
  );
}

function CodeInput({ id, field, value, readOnly, onChange }: InputProps) {
  const box = useRef<HTMLInputElement>(null);
  const [term, setTerm] = useState<string | null>(null);
  const [rows, setRows] = useState<CodeRow[]>([]);
  const q = useDebounced(term, 200);
  useEffect(() => {
    if (q === null || !field.table) return;
    let live = true;
    searchCodes(field.table, q)
      .then((found) => live && setRows(found))
      .catch(() => live && setRows([]));
    return () => {
      live = false;
    };
  }, [field.table, q]);
  const pick = () => {
    box.current?.focus();
    try {
      box.current?.showPicker();
    } catch {
      // Not every browser opens a datalist on request; typing still does.
    }
  };
  return (
    <>
      <input
        ref={box}
        id={id}
        className="fbox__input fbox__input--code"
        list={`${id}-codes`}
        value={value === null ? "" : String(value)}
        readOnly={readOnly}
        autoComplete="off"
        spellCheck={false}
        onFocus={() => setTerm(value === null ? "" : String(value))}
        onChange={(e) => {
          setTerm(e.target.value);
          onChange({ value: e.target.value || null });
        }}
      />
      <datalist id={`${id}-codes`}>
        {rows.map((r) => (
          <option key={r.code} value={r.code}>
            {r.label}
          </option>
        ))}
      </datalist>
      {!readOnly && (
        <button type="button" className="fbox__tool" tabIndex={-1} aria-label="Pick from the table" onClick={pick}>
          <Icon name="chevronDown" size={14} />
        </button>
      )}
    </>
  );
}
