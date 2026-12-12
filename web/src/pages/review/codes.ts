import { api } from "../../api/client";
import type { MasterRecord, Row, Value } from "../../api/types";
import { profileOnce } from "../../lib/profile";

export interface CodeRow {
  code: string;
  label: string;
  master: MasterRecord;
}

const seen = new Map<string, CodeRow>();

const text = (row: Row, column: string) => (row[column] == null ? null : String(row[column]));

/** Directory rows matching `q`, remembered so a picked code can show its record. */
export async function searchCodes(table: string, q: string): Promise<CodeRow[]> {
  const [profile, rows] = await Promise.all([profileOnce().catch(() => null), api.tableRows(table, q, 20)]);
  const key = profile?.tables.find((t) => t.name === table)?.key ?? "code";
  return rows.map((row) => {
    const master = {
      name: text(row, "name"),
      street: text(row, "street"),
      postcode: text(row, "postcode"),
      city: text(row, "city"),
      country: text(row, "country"),
    };
    const found = { code: String(row[key] ?? ""), label: describe(master), master };
    seen.set(`${table}:${found.code}`, found);
    return found;
  });
}

export const seenCode = (table: string | null, code: Value) => (table ? seen.get(`${table}:${code}`) : undefined);

export const describe = (m: MasterRecord) =>
  [m.name, [m.city, m.country].filter(Boolean).join(" ")].filter(Boolean).join(", ");
