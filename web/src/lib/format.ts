const grouped = new Intl.NumberFormat("en-US");
const dayMonth = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const dayMonthYear = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const hourMinute = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });

export const formatInt = (n: number) => grouped.format(Math.round(n));

/** Token counts the short way: 1156416 is 1.16M. */
export function compact(n: number): string {
  if (n >= 1e6) return `${+(n / 1e6).toFixed(2)}M`;
  if (n >= 1e4) return `${+(n / 1e3).toFixed(0)}K`;
  if (n >= 1e3) return `${+(n / 1e3).toFixed(1)}K`;
  return String(Math.round(n));
}

/** A share as a percentage, with two decimals where every one counts (99.98%). */
export function share(fraction: number): string {
  const digits = fraction >= 0.99 && fraction < 1 ? 2 : fraction < 0.1 && fraction > 0 ? 1 : 0;
  return `${(fraction * 100).toFixed(digits)}%`;
}

export function usd(n: number): string {
  const digits = n === 0 || n >= 0.1 ? 2 : n >= 0.001 ? 3 : 4;
  return `$${n.toFixed(digits)}`;
}

export const seconds = (s: number) => (s < 10 ? `${s.toFixed(1)} s` : `${Math.round(s)} s`);

/** Elapsed time as m:ss. */
/** A running time: m:ss under an hour, then hours and minutes, then whole days. */
export function clock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  if (total < 3600) return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
  if (total < 86400) {
    const minutes = Math.floor(total / 60) % 60;
    return `${Math.floor(total / 3600)} h${minutes ? ` ${minutes} min` : ""}`;
  }
  return `${Math.floor(total / 86400)} d`;
}

export function received(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  if (d.toDateString() === now.toDateString()) return hourMinute.format(d);
  return d.getFullYear() === now.getFullYear() ? `${dayMonth.format(d)} ${hourMinute.format(d)}` : dayMonthYear.format(d);
}

export function dateTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : `${dayMonthYear.format(d)}, ${hourMinute.format(d)}`;
}

export function bytes(n: number): string {
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)} MB`;
  return n >= 1e3 ? `${Math.round(n / 1e3)} KB` : `${n} B`;
}

const ACRONYMS = new Set(["api", "csv", "edi", "http", "https", "id", "imap", "json", "smtp", "ssl", "starttls", "tls", "tms", "url", "xml"]);

/** "base_url" reads as "Base URL": underscores as spaces, known acronyms in capitals. */
export function humanize(key: string): string {
  const text = key
    .split("_")
    .map((word) => (ACRONYMS.has(word.toLowerCase()) ? word.toUpperCase() : word))
    .join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** "Marta Visser <m.visser@example.com>" reads as "Marta Visser". */
export const senderName = (sender: string) => sender.replace(/\s*<[^>]*>\s*$/, "").replace(/^"|"$/g, "") || sender;

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
