import type { FieldType, Value } from "../api/types";
import { isoToDisplay, toIsoDate } from "./dates";

export type Parsed = { value: Value } | { error: string };

const CLOCK = /^(\d{1,2})(?:[:.hH]?(\d{2}))?$/;
const GROUPED = /^\d{1,3}([.,]\d{3})+$/;
const WHOLE = /^\d+$/;
const DECIMAL = /^\d+(?:[.,]\d+)?$/;

export const PLACEHOLDER: Partial<Record<FieldType, string>> = { date: "DD-MM-YYYY", time: "HH:MM" };

export const isEmpty = (v: Value | undefined) => v === null || v === undefined || String(v).trim() === "";

export const sameValue = (a: Value | undefined, b: Value | undefined) =>
  String(a ?? "").trim() === String(b ?? "").trim();

export function toText(type: FieldType, value: Value): string {
  if (value === null) return "";
  return type === "date" ? isoToDisplay(String(value)) : String(value);
}

/** Text from a form control as the typed value the API expects. */
export function fromText(type: FieldType, text: string, ref?: string): Parsed {
  const s = text.trim();
  if (!s) return { value: null };
  switch (type) {
    case "date": {
      const iso = toIsoDate(s, ref);
      return iso ? { value: iso } : { error: "Type the date as day-month-year, like 08-12-2026." };
    }
    case "time": {
      const m = CLOCK.exec(s);
      const [h, min] = m ? [+m[1], +(m[2] ?? 0)] : [99, 0];
      return h < 24 && min < 60
        ? { value: `${String(h).padStart(2, "0")}:${String(min).padStart(2, "0")}` }
        : { error: "Type the time as HH:MM, like 08:30." };
    }
    case "integer":
    case "weight": {
      const digits = s.replace(/\s/g, "");
      const whole = GROUPED.test(digits) ? digits.replace(/[.,]/g, "") : digits;
      return WHOLE.test(whole) ? { value: Number(whole) } : { error: "Type a whole number." };
    }
    case "decimal": {
      const n = s.replace(/\s/g, "");
      return DECIMAL.test(n) ? { value: Number(n.replace(",", ".")) } : { error: "Type a number, like 13.6." };
    }
    default:
      return { value: s };
  }
}
