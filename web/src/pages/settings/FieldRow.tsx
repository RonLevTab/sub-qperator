import { useEffect, useRef, useState, type ReactNode } from "react";
import type { FieldDef, FieldType, Origin } from "../../api/types";
import { Button } from "../../components/Button";
import { cx } from "../../lib/cx";

const TYPES: FieldType[] = ["text", "reference", "code", "enum", "date", "time", "integer", "weight", "decimal"];
const ORIGINS: [Origin, string][] = [
  ["mail", "The mail only"],
  ["either", "Mail or desk habit"],
  ["habit", "Desk habit"],
];

interface Props {
  field: FieldDef;
  index: number;
  count: number;
  directories: string[];
  errors?: Record<string, string>;
  onChange: (field: FieldDef) => void;
  onMove: (step: number) => void;
  onRemove: () => void;
}

/** A new type drops the settings only another type has: values belong to enums, a table to codes. */
function retype(field: FieldDef, type: FieldType, directories: string[]): FieldDef {
  const next: FieldDef = { ...field, type };
  if (type === "enum") next.values = field.values ?? [];
  else delete next.values;
  if (type === "code") next.table = field.table ?? directories[0] ?? null;
  else {
    delete next.table;
    delete next.fill;
  }
  return next;
}

export function FieldRow({ field: f, index, count, directories, errors = {}, onChange, onMove, onRemove }: Props) {
  const [more, setMore] = useState(false);
  const set = (patch: Partial<FieldDef>) => onChange({ ...f, ...patch });
  const cell = (column: string, control: ReactNode, error = errors[column]) => (
    <td className={cx(error && "ftable__bad")}>
      {control}
      {error && <span className="ftable__err">{error}</span>}
    </td>
  );
  const name = f.label || f.key || "this field";
  return (
    <>
      <tr data-row={index}>
        <td className="ftable__order">
          <Button variant="ghost" size="sm" icon="chevronUp" aria-label={`Move ${name} up`} data-move="-1" disabled={index === 0} onClick={() => onMove(-1)} />
          <Button
            variant="ghost"
            size="sm"
            icon="chevronDown"
            aria-label={`Move ${name} down`}
            data-move="1"
            disabled={index === count - 1}
            onClick={() => onMove(1)}
          />
        </td>
        {cell(
          "key",
          <input className="input input--code" aria-label="Key" value={f.key} onChange={(e) => set({ key: e.target.value })} />,
          errors.key ?? errors.row,
        )}
        {cell("label", <input className="input" aria-label="Label" value={f.label} onChange={(e) => set({ label: e.target.value })} />)}
        {cell(
          "type",
          <select className="select" aria-label="Type" value={f.type} onChange={(e) => onChange(retype(f, e.target.value as FieldType, directories))}>
            {TYPES.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>,
        )}
        {cell(
          "group",
          <input className="input" aria-label="Group" list="field-groups" value={f.group ?? ""} onChange={(e) => set({ group: e.target.value })} />,
        )}
        <td className="ftable__center">
          <input type="checkbox" className="ftable__check" aria-label="Mandatory" checked={Boolean(f.required)} onChange={(e) => set({ required: e.target.checked })} />
        </td>
        {cell(
          "origin",
          <select className="select" aria-label="Comes from" value={f.origin ?? "either"} onChange={(e) => set({ origin: e.target.value as Origin })}>
            {ORIGINS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>,
        )}
        {f.type === "code"
          ? cell(
              "table",
              <select className="select" aria-label="Table" value={f.table ?? ""} onChange={(e) => set({ table: e.target.value })}>
                {directories.map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>,
            )
          : cell("values", f.type === "enum" && <ListInput values={f.values ?? []} onChange={(values) => set({ values })} />)}
        {cell(
          "hint",
          <textarea className="input ftable__hint" rows={1} aria-label="Hint" value={f.hint ?? ""} onChange={(e) => set({ hint: e.target.value })} />,
        )}
        <td className="ftable__end">
          <Button variant="ghost" size="sm" aria-expanded={more} onClick={() => setMore(!more)}>
            Limits
          </Button>
          <Button variant="ghost" size="sm" icon="trash" aria-label={`Remove ${name}`} onClick={onRemove} />
        </td>
      </tr>
      {more && (
        <tr className="ftable__more">
          <td />
          <td colSpan={9}>
            <Limits field={f} errors={errors} onChange={set} />
          </td>
        </tr>
      )}
    </>
  );
}

function Limits({ field: f, errors, onChange }: { field: FieldDef; errors: Record<string, string>; onChange: (patch: Partial<FieldDef>) => void }) {
  // The bounds travel as decimal text, the length as a whole number.
  const setNumber = (key: "min" | "max" | "max_length", text: string) => {
    const patch: Partial<FieldDef> = {};
    if (key === "max_length") patch.max_length = text === "" ? null : Number(text);
    else patch[key] = text === "" ? null : text;
    onChange(patch);
  };
  const number = (key: "min" | "max" | "max_length", label: string) => (
    <label className="limit">
      {label}
      <input type="number" className="input" value={f[key] ?? ""} onChange={(e) => setNumber(key, e.target.value)} />
      {errors[key] && <span className="ftable__err">{errors[key]}</span>}
    </label>
  );
  return (
    <div className="limits">
      {number("min", "Lowest")}
      {number("max", "Highest")}
      {number("max_length", "Longest text")}
      <label className="limit">
        Role
        <input className="input input--code" value={f.role ?? ""} onChange={(e) => onChange({ role: e.target.value || null })} />
      </label>
    </div>
  );
}

/** A comma-separated list that keeps what is typed while it has focus. */
function ListInput({ values, onChange }: { values: string[]; onChange: (values: string[]) => void }) {
  const [text, setText] = useState(values.join(", "));
  const editing = useRef(false);
  useEffect(() => {
    if (!editing.current) setText(values.join(", "));
  }, [values]);
  return (
    <input
      className="input"
      aria-label="Allowed values, separated by commas"
      value={text}
      onFocus={() => (editing.current = true)}
      onBlur={() => {
        editing.current = false;
        setText(values.join(", "));
      }}
      onChange={(e) => {
        setText(e.target.value);
        onChange(e.target.value.split(",").map((v) => v.trim()).filter(Boolean));
      }}
    />
  );
}
