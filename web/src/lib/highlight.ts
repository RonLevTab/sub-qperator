export interface Span {
  key: string;
  start: number;
  end: number;
}

export interface Segment {
  text: string;
  start: number;
  keys: string[];
}

/** The text cut at every span edge; each piece lists the spans that cover it, in span order. */
export function segments(text: string, spans: Span[]): Segment[] {
  const valid = spans
    .filter((s) => s.start >= 0 && s.start < text.length && s.end > s.start)
    .map((s) => ({ ...s, end: Math.min(s.end, text.length) }));
  const cuts = [...new Set([0, text.length, ...valid.flatMap((s) => [s.start, s.end])])].sort((a, b) => a - b);
  return cuts.slice(0, -1).map((start, i) => {
    const end = cuts[i + 1];
    return { text: text.slice(start, end), start, keys: valid.filter((s) => s.start <= start && s.end >= end).map((s) => s.key) };
  });
}

/** The field a click on shared text goes to: the one after the current, so clicks cycle. */
export function nextKey(keys: string[], current: string | null): string {
  const at = current ? keys.indexOf(current) : -1;
  return keys[(at + 1) % keys.length];
}
