import { useRef, type KeyboardEvent } from "react";
import { cx } from "../../lib/cx";

interface Props {
  value: string;
  label: string;
  errorLine?: number;
  onChange: (value: string) => void;
}

/** A monospace editor with line numbers; Tab indents, Escape leaves the box. */
export function CodeEditor({ value, label, errorLine, onChange }: Props) {
  const gutter = useRef<HTMLDivElement>(null);
  const lines = value.split("\n").length;
  const keys = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Escape") return e.currentTarget.blur();
    if (e.key !== "Tab" || e.shiftKey) return;
    e.preventDefault();
    const box = e.currentTarget;
    box.setRangeText("  ", box.selectionStart, box.selectionEnd, "end");
    onChange(box.value);
  };
  return (
    <div className="code">
      <div className="code__gutter" ref={gutter} aria-hidden="true">
        {Array.from({ length: lines }, (_, i) => (
          <span key={i} className={cx(i + 1 === errorLine && "code__bad")}>
            {i + 1}
          </span>
        ))}
      </div>
      <textarea
        className="code__text"
        aria-label={label}
        value={value}
        wrap="off"
        spellCheck={false}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={keys}
        onScroll={(e) => {
          if (gutter.current) gutter.current.scrollTop = e.currentTarget.scrollTop;
        }}
      />
    </div>
  );
}
