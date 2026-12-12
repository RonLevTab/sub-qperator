import { useEffect, useMemo, useRef, type MouseEvent } from "react";
import type { OrderField } from "../../api/types";
import { cx } from "../../lib/cx";
import { nextKey, segments, type Span } from "../../lib/highlight";
import { scrollMotion } from "../../lib/hooks";

interface Props {
  text: string;
  fields: OrderField[];
  lit: string | null;
  onPick: (key: string) => void;
}

/** The mail as Savant read it, every quoted value marked in the colour of its source. */
export function MailText({ text, fields, lit, onPick }: Props) {
  const box = useRef<HTMLPreElement>(null);
  const byKey = useMemo(() => new Map(fields.map((f) => [f.key, f])), [fields]);
  const pieces = useMemo(() => {
    const spans: Span[] = fields.flatMap((f) => (f.quote_span ? [{ key: f.key, start: f.quote_span[0], end: f.quote_span[1] }] : []));
    return segments(text, spans);
  }, [text, fields]);

  useEffect(() => {
    if (!lit) return;
    const timer = setTimeout(
      () => box.current?.querySelector(`[data-keys~="${lit}"]`)?.scrollIntoView({ block: "nearest", behavior: scrollMotion() }),
      120,
    );
    return () => clearTimeout(timer);
  }, [lit]);

  const pick = (e: MouseEvent) => {
    const keys = (e.target as HTMLElement).closest("mark")?.dataset.keys?.split(" ");
    if (keys) onPick(nextKey(keys, lit));
  };

  return (
    <pre ref={box} className="mailtext" onClick={pick}>
      {pieces.map((p) => {
        if (!p.keys.length) return p.text;
        const shown = lit && p.keys.includes(lit) ? lit : p.keys[0];
        return (
          <mark
            key={p.start}
            className={cx("hl", shown === lit && "hl--lit", p.keys.length > 1 && "hl--shared")}
            data-source={byKey.get(shown)?.source}
            data-keys={p.keys.join(" ")}
            title={p.keys.map((k) => byKey.get(k)?.label).join(", ")}
          >
            {p.text}
          </mark>
        );
      })}
    </pre>
  );
}
