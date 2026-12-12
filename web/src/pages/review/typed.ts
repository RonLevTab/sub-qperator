import type { FieldDef, OrderField, Values } from "../../api/types";

const BLANK = {
  required: false,
  value: null,
  model_value: null,
  source: "empty",
  quote: "",
  quote_span: null,
  past_orders: [],
  note: "",
  flags: [],
  edited: false,
  master: null,
  habit: [],
} satisfies Partial<OrderField>;

const number = (v?: string | null) => (v == null ? null : Number(v));

/** An empty box for every field of the profile, none mandatory: Savant fills what is left empty. */
export const blankFields = (defs: FieldDef[]): OrderField[] =>
  defs.map((d) => ({
    ...BLANK,
    key: d.key,
    label: d.label,
    type: d.type,
    group: d.group,
    origin: d.origin,
    hint: d.hint,
    values: d.values ?? [],
    table: d.table ?? null,
    min: number(d.min),
    max: number(d.max),
    max_length: d.max_length ?? null,
  }));

/** What an order typed by hand sends: every filled box as text, in the field's own form. */
export const typedValues = (values: Values): Record<string, string> =>
  Object.fromEntries(
    Object.entries(values)
      .map(([k, v]) => [k, v === null ? "" : String(v).trim()] as const)
      .filter(([, v]) => v),
  );
