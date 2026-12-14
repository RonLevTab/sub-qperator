import type { MailAttachment, OrderField } from "../api/types";

const HEADER = /\n\n=== Attachment: (.*) ===\n/g;

/**
 * The attachment a value was read from, by name, or null when it came from the mail's own text.
 * A quote found in the mail's text sits under the heading of the attachment it was read from; a quote that is
 * not in the text at all was read from a file sent to Savant whole (a PDF, a scan), which is only known when the
 * mail has one such file.
 */
export function attachmentOf(field: OrderField, mailText: string, attachments: MailAttachment[]): string | null {
  if (field.source !== "mail" || !field.quote) return null;
  if (field.quote_span) {
    let name: string | null = null;
    for (const m of mailText.matchAll(HEADER)) {
      if ((m.index ?? 0) > field.quote_span[0]) break;
      name = m[1];
    }
    return name;
  }
  const whole = attachments.filter((a) => a.to_model);
  return whole.length === 1 ? whole[0].filename : null;
}

/** Every field's attachment, for the fields read from one. */
export function attachmentsOf(fields: OrderField[], mailText: string, attachments: MailAttachment[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const f of fields) {
    const name = attachmentOf(f, mailText, attachments);
    if (name) out[f.key] = name;
  }
  return out;
}

const squash = (s: string) => s.replace(/\s+/g, "").toLowerCase();

/**
 * Where a page's text holds a quote: one list of piece indices per occurrence. The pieces are joined without
 * their spaces, so a quote split over several pieces, or spaced differently, is still found.
 */
export function occurrencesOf(pieces: string[], quote: string): number[][] {
  const needle = squash(quote);
  if (!needle) return [];
  const owner: number[] = [];
  let hay = "";
  pieces.forEach((p, i) => {
    const s = squash(p);
    hay += s;
    for (let k = 0; k < s.length; k++) owner.push(i);
  });
  const found: number[][] = [];
  for (let at = hay.indexOf(needle); at !== -1; at = hay.indexOf(needle, at + 1)) {
    found.push([...new Set(owner.slice(at, at + needle.length))]);
  }
  return found;
}

/**
 * Which occurrences to mark, for each value: a value printed once is marked there; a value printed several
 * times (a plan of five loads with the same weight on two lines) is marked on the lines that hold a value printed
 * once, this order's own line, when any of its occurrences is there, else everywhere.
 */
export function pickOccurrences(found: number[][][], lineOf: (piece: number) => number): number[][][] {
  const anchors = new Set(found.filter((occ) => occ.length === 1).flatMap((occ) => occ[0].map(lineOf)));
  return found.map((occ) => {
    if (occ.length < 2 || !anchors.size) return occ;
    const own = occ.filter((o) => o.some((i) => anchors.has(lineOf(i))));
    return own.length ? own : occ;
  });
}
