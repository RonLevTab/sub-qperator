// Dates stay ISO (YYYY-MM-DD) in the order; the operator reads and types them day first.

const ISO = /^(\d{4})-(\d{2})-(\d{2})$/;
const DAY_FIRST = /^(\d{1,2})[-./ ](\d{1,2})(?:[-./ ](\d{4}|\d{2}))?$/;
const COMPACT = /^(\d{2})(\d{2})(\d{4})$/;
const DAY_MS = 86_400_000;

export function isoToDisplay(iso: string | null | undefined): string {
  const m = iso ? ISO.exec(iso) : null;
  return m ? `${m[3]}-${m[2]}-${m[1]}` : (iso ?? "");
}

/** What an operator typed, as an ISO date, or null when it is not one. A missing year is placed near `ref`. */
export function toIsoDate(text: string, ref?: string): string | null {
  const s = text.trim();
  const iso = ISO.exec(s);
  if (iso) return checked(+iso[1], +iso[2], +iso[3]);
  const m = DAY_FIRST.exec(s) ?? COMPACT.exec(s);
  if (!m) return null;
  if (m[3]) return checked(m[3].length === 2 ? 2000 + +m[3] : +m[3], +m[2], +m[1]);
  return nearYear(+m[1], +m[2], ref);
}

function checked(year: number, month: number, day: number): string | null {
  const d = new Date(Date.UTC(year, month - 1, day));
  if (d.getUTCFullYear() !== year || d.getUTCMonth() !== month - 1 || d.getUTCDate() !== day) return null;
  return d.toISOString().slice(0, 10);
}

function nearYear(day: number, month: number, ref?: string): string | null {
  const anchor = ref ? new Date(ref.slice(0, 10)) : new Date();
  if (Number.isNaN(anchor.getTime())) return null;
  const year = anchor.getUTCFullYear();
  for (const y of [year, year + 1, year - 1]) {
    const iso = checked(y, month, day);
    const days = iso ? (Date.parse(iso) - Date.parse(anchor.toISOString().slice(0, 10))) / DAY_MS : NaN;
    if (iso && days >= -120 && days <= 300) return iso;
  }
  return null;
}
