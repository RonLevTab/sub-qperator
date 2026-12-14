import { useState, type KeyboardEvent, type PointerEvent } from "react";

export interface Column {
  key: string;
  label: string;
  /** The starting width in pixels; none for the one column that takes the room left. */
  width?: number;
}

const MIN = 56;

const saved = (store: string): Record<string, number> => {
  try {
    const value = JSON.parse(localStorage.getItem(store) ?? "{}");
    return value && typeof value === "object" ? value : {};
  } catch {
    return {};
  }
};

/** Column widths a person sets by dragging a header's edge, kept in the browser for the next visit. */
export function useColumns(store: string, columns: Column[]) {
  const [widths, setWidths] = useState<Record<string, number>>(() => saved(store));
  const keep = (next: Record<string, number>) => {
    setWidths(next);
    try {
      localStorage.setItem(store, JSON.stringify(next));
    } catch {
      /* a browser that keeps nothing still resizes for this visit */
    }
  };
  const width = (c: Column) => {
    if (c.width === undefined) return undefined;
    const kept = widths[c.key];
    return typeof kept === "number" && Number.isFinite(kept) ? Math.max(MIN, kept) : c.width;
  };
  return {
    width,
    /** The table is never narrower than its fixed columns plus room for the free one. */
    minWidth: columns.reduce((sum, c) => sum + (width(c) ?? 320), 0),
    resize: (key: string, px: number) => keep({ ...widths, [key]: Math.max(MIN, Math.round(px)) }),
    reset: (key: string) => {
      const { [key]: _, ...rest } = widths;
      keep(rest);
    },
  };
}

interface GripProps {
  label: string;
  onResize: (px: number) => void;
  onReset: () => void;
}

/** The handle on a header's right edge: drag it, or focus it and use the arrow keys; a double click resets. */
export function ColumnGrip({ label, onResize, onReset }: GripProps) {
  const start = (e: PointerEvent<HTMLSpanElement>) => {
    const grip = e.currentTarget;
    const from = grip.parentElement?.getBoundingClientRect().width ?? 0;
    const x = e.clientX;
    grip.setPointerCapture?.(e.pointerId);
    const move = (ev: globalThis.PointerEvent) => onResize(from + ev.clientX - x);
    const end = () => {
      grip.removeEventListener("pointermove", move);
      grip.removeEventListener("pointerup", end);
      grip.removeEventListener("pointercancel", end);
    };
    grip.addEventListener("pointermove", move);
    grip.addEventListener("pointerup", end);
    grip.addEventListener("pointercancel", end);
    e.preventDefault();
  };
  const key = (e: KeyboardEvent<HTMLSpanElement>) => {
    const step = e.key === "ArrowRight" ? 16 : e.key === "ArrowLeft" ? -16 : 0;
    if (!step) return;
    e.preventDefault();
    onResize((e.currentTarget.parentElement?.getBoundingClientRect().width ?? 0) + step);
  };
  return (
    <span
      role="separator"
      aria-orientation="vertical"
      aria-label={`Resize ${label}`}
      title="Drag to resize, double-click to reset"
      tabIndex={0}
      className="ftable__grip"
      onPointerDown={start}
      onDoubleClick={onReset}
      onKeyDown={key}
    />
  );
}
