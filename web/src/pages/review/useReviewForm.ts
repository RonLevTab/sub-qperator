import { useEffect, useMemo, useState } from "react";
import type { Flag, Issue, OrderDetail, OrderField, Value, Values } from "../../api/types";
import { isEmpty, sameValue, type Parsed } from "../../lib/values";

const MANDATORY_EMPTY: Flag = { code: "required_empty", message: "A mandatory field is empty.", level: "warn" };

/** The flags that still stand: Savant's while its value stays, else only a mandatory field left empty. */
export function openFlags(field: OrderField, value: Value): Flag[] {
  if (sameValue(value, field.model_value)) return field.flags;
  return field.required && isEmpty(value) ? [MANDATORY_EMPTY] : [];
}

/** The values as the API takes them: text trimmed, an empty box as null. */
export const payload = (values: Values): Values =>
  Object.fromEntries(Object.entries(values).map(([k, v]) => [k, typeof v === "string" ? v.trim() || null : v]));

/** A 422's messages, by the field key its location names. */
export function fieldErrors(issues: Issue[], keys: string[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const issue of issues) {
    const key = issue.loc.map(String).find((k) => keys.includes(k));
    if (key) out[key] = issue.msg;
  }
  return out;
}

const without = (errors: Record<string, string>, key: string) => {
  const next = { ...errors };
  delete next[key];
  return next;
};

export function useReviewForm(order: OrderDetail) {
  const saved = useMemo(() => Object.fromEntries(order.fields.map((f) => [f.key, f.value])) as Values, [order.fields]);
  const [values, setValues] = useState(saved);
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    setValues(saved);
    setErrors({});
  }, [saved]);

  const change = (key: string, parsed: Parsed) => {
    if ("error" in parsed) return setErrors((e) => ({ ...e, [key]: parsed.error }));
    setErrors((e) => without(e, key));
    setValues((v) => ({ ...v, [key]: parsed.value }));
  };

  return {
    values,
    errors,
    setErrors,
    change,
    reset: (field: OrderField) => change(field.key, { value: field.model_value }),
    edited: (field: OrderField) => !sameValue(values[field.key], field.model_value),
    dirty: order.fields.some((f) => !sameValue(values[f.key], saved[f.key])),
    warnings: order.fields.flatMap((field) =>
      openFlags(field, values[field.key] ?? null)
        .filter((flag) => flag.level === "warn")
        .map((flag) => ({ field, flag })),
    ),
  };
}

export type ReviewForm = ReturnType<typeof useReviewForm>;
export type Warning = ReviewForm["warnings"][number];
