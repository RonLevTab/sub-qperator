// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it } from "vitest";
import { ColumnGrip, useColumns, type Column } from "./columns";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const STORE = "test-columns";
const COLUMNS: Column[] = [
  { key: "a", label: "Alpha", width: 100 },
  { key: "b", label: "Bravo", width: 200 },
  { key: "free", label: "Free" },
];

beforeEach(() => localStorage.clear());
afterEach(() => {
  document.body.innerHTML = "";
  localStorage.clear();
});

/** A header row as the Fields table draws it: every column with a width has a grip. */
function Harness() {
  const cols = useColumns(STORE, COLUMNS);
  return (
    <table data-min={cols.minWidth}>
      <thead>
        <tr>
          {COLUMNS.map((c) => (
            <th key={c.key} data-key={c.key} data-width={cols.width(c) ?? "free"}>
              {c.label}
              {c.width !== undefined && (
                <ColumnGrip label={c.label} onResize={(px) => cols.resize(c.key, px)} onReset={() => cols.reset(c.key)} />
              )}
            </th>
          ))}
        </tr>
      </thead>
    </table>
  );
}

function show() {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() => root.render(<Harness />));
  const th = (key: string) => host.querySelector<HTMLElement>(`th[data-key="${key}"]`)!;
  const grip = (key: string) => th(key).querySelector<HTMLElement>('[role="separator"]')!;
  const width = (key: string) => th(key).dataset.width;
  /** jsdom lays nothing out: the header reports the width it is drawn at. */
  const drawnAt = (key: string, px: number) => (th(key).getBoundingClientRect = () => ({ width: px }) as DOMRect);
  return { host, root, th, grip, width, drawnAt };
}

const pointer = (type: string, clientX: number) =>
  typeof PointerEvent === "function"
    ? new PointerEvent(type, { bubbles: true, cancelable: true, clientX, pointerId: 1 })
    : new MouseEvent(type, { bubbles: true, cancelable: true, clientX });

const press = (el: HTMLElement, key: string) => el.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));

it("starts at the declared widths, the free column with none, and no grip on it", () => {
  const { host, root, width, grip, th } = show();
  expect(width("a")).toBe("100");
  expect(width("b")).toBe("200");
  expect(width("free")).toBe("free");
  expect(th("free").querySelector('[role="separator"]')).toBeNull();
  expect(grip("a").getAttribute("aria-label")).toBe("Resize Alpha");
  expect(grip("a").getAttribute("aria-orientation")).toBe("vertical");
  expect(grip("a").tabIndex).toBe(0);
  // the fixed columns plus room for the free one
  expect(host.querySelector("table")?.dataset.min).toBe(String(100 + 200 + 320));
  act(() => root.unmount());
});

it("follows a pointer drag from the header's drawn width, and stops when the pointer is let go", () => {
  const { root, grip, width, drawnAt } = show();
  drawnAt("a", 100);
  act(() => void grip("a").dispatchEvent(pointer("pointerdown", 50)));
  act(() => void grip("a").dispatchEvent(pointer("pointermove", 90)));
  expect(width("a")).toBe("140");
  act(() => void grip("a").dispatchEvent(pointer("pointermove", 120.4)));
  expect(width("a")).toBe("170");
  act(() => void grip("a").dispatchEvent(pointer("pointerup", 120)));
  act(() => void grip("a").dispatchEvent(pointer("pointermove", 400)));
  expect(width("a")).toBe("170");
  expect(JSON.parse(localStorage.getItem(STORE) ?? "{}")).toEqual({ a: 170 });
  act(() => root.unmount());
});

it("steps 16px with ArrowRight and ArrowLeft, and ignores other keys", () => {
  const { root, grip, width, drawnAt } = show();
  drawnAt("b", 200);
  act(() => void press(grip("b"), "ArrowRight"));
  expect(width("b")).toBe("216");
  drawnAt("b", 216);
  act(() => void press(grip("b"), "ArrowLeft"));
  act(() => void press(grip("b"), "Enter"));
  expect(width("b")).toBe("200");
  act(() => root.unmount());
});

it("never goes below 56px", () => {
  const { root, grip, width, drawnAt } = show();
  drawnAt("a", 60);
  act(() => void press(grip("a"), "ArrowLeft"));
  expect(width("a")).toBe("56");
  drawnAt("a", 100);
  act(() => void grip("a").dispatchEvent(pointer("pointerdown", 200)));
  act(() => void grip("a").dispatchEvent(pointer("pointermove", 0)));
  expect(width("a")).toBe("56");
  act(() => root.unmount());
});

it("resets a column on double-click and keeps the others", () => {
  const { root, grip, width, drawnAt } = show();
  drawnAt("a", 100);
  drawnAt("b", 200);
  act(() => void press(grip("a"), "ArrowRight"));
  act(() => void press(grip("b"), "ArrowRight"));
  act(() => void grip("a").dispatchEvent(new MouseEvent("dblclick", { bubbles: true })));
  expect(width("a")).toBe("100");
  expect(width("b")).toBe("216");
  expect(JSON.parse(localStorage.getItem(STORE) ?? "{}")).toEqual({ b: 216 });
  act(() => root.unmount());
});

it("reads the widths kept in the browser on the next visit", () => {
  localStorage.setItem(STORE, JSON.stringify({ a: 150 }));
  const { host, root, width } = show();
  expect(width("a")).toBe("150");
  expect(width("b")).toBe("200");
  expect(host.querySelector("table")?.dataset.min).toBe(String(150 + 200 + 320));
  act(() => root.unmount());
});

for (const bad of ["{not json", "null", "42"]) {
  it(`ignores what is kept when it is not a set of widths (${bad})`, () => {
    localStorage.setItem(STORE, bad);
    const { root, width } = show();
    expect(width("a")).toBe("100");
    expect(width("b")).toBe("200");
    act(() => root.unmount());
  });
}
