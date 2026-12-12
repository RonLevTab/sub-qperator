import { api } from "../../api/client";
import type { MasterRecord, Value } from "../../api/types";
import { profileOnce } from "../../lib/profile";

export interface CodeRow {
  code: string;
  label: string;
  master: MasterRecord;
}

const seen = new Map<string, CodeRow>();
const RECORD = ["name", "street", "postcode", "city", "country"];

/** Directory rows matching `q`, remembered so a picked code can show its record. */
export async function searchCodes(table: string, q: string): Promise<CodeRow[]> {
  const [profile, found] = await Promise.all([profileOnce().catch(() => null), api.tableRows(table, q, 20)]);
  const key = profile?.tables.find((t) => t.name === table)?.key ?? "code";
  return found.rows.map((row) => {
    const master = Object.fromEntries(RECORD.filter((column) => row[column]).map((column) => [column, row[column]]));
    const hit = { code: row[key] ?? "", label: describe(master), master };
    seen.set(`${table}:${hit.code}`, hit);
    return hit;
  });
}

export const seenCode = (table: string | null, code: Value) => (table ? seen.get(`${table}:${code}`) : undefined);

export const describe = (m: MasterRecord) =>
  [m.name, [m.city, m.country].filter(Boolean).join(" ")].filter(Boolean).join(", ");
