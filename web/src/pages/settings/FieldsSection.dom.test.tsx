// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FieldsSection } from "./FieldsSection";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

const profile = {
  hash: "h1",
  warnings: [],
  profile: {
    tables: [],
    fields: [
      { key: "load_ref", label: "Load reference", type: "reference", group: "Order", required: true, origin: "mail", hint: "The PO" },
    ],
  },
};

beforeEach(() => localStorage.clear());
afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
  localStorage.clear();
});

async function show() {
  const fetch = vi.fn(async (_url: string, init?: RequestInit) => ({
    ok: true,
    status: 200,
    text: async () => JSON.stringify(init?.method === "PUT" ? { ...profile, profile: JSON.parse(String(init.body)) } : profile),
  }) as Response);
  vi.stubGlobal("fetch", fetch);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<FieldsSection />);
    await tick();
    await tick();
  });
  return { host, root, fetch };
}

function type(box: HTMLTextAreaElement, value: string) {
  const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
  set.call(box, value);
  box.dispatchEvent(new Event("input", { bubbles: true }));
}

it("edits the hint in a textarea, and the edit changes the field that is saved", async () => {
  const { host, root, fetch } = await show();
  const hint = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Hint"]');
  expect(hint).not.toBeNull();
  expect(hint?.value).toBe("The PO");
  expect(host.querySelector('input[aria-label="Hint"]')).toBeNull();
  const save = [...host.querySelectorAll("button")].find((b) => b.textContent === "Save")!;
  expect(save.disabled).toBe(true);
  act(() => type(hint!, "The customer's PO,\non two lines"));
  expect(hint?.value).toBe("The customer's PO,\non two lines");
  expect(save.disabled).toBe(false);
  await act(async () => {
    save.click();
    await tick();
  });
  const [, init] = fetch.mock.calls.find(([, init]) => init?.method === "PUT") ?? [];
  expect(JSON.parse(String(init?.body)).fields[0].hint).toBe("The customer's PO,\non two lines");
  act(() => root.unmount());
});

it("puts a resize handle on every data column but Hint, and none on the order and action columns", async () => {
  const { host, root } = await show();
  const heads = [...host.querySelectorAll("thead th")];
  const grips = [...host.querySelectorAll('thead [role="separator"]')].map((g) => g.getAttribute("aria-label"));
  expect(grips).toEqual([
    "Resize Key",
    "Resize Label",
    "Resize Type",
    "Resize Group",
    "Resize Mandatory",
    "Resize Comes from",
    "Resize Values or table",
  ]);
  const hint = heads.find((th) => th.textContent === "Hint");
  expect(hint?.querySelector('[role="separator"]')).toBeNull();
  expect(heads[0].getAttribute("aria-label")).toBe("Order");
  expect(heads.at(-1)?.getAttribute("aria-label")).toBe("Actions");
  const cols = [...host.querySelectorAll<HTMLElement>("colgroup col")].map((c) => c.style.width);
  expect(cols).toEqual(["68px", "180px", "160px", "112px", "100px", "92px", "172px", "190px", "", "104px"]);
  act(() => root.unmount());
});

it("draws the widths kept under sub-qperator-field-columns, and keeps a resized one there", async () => {
  localStorage.setItem("sub-qperator-field-columns", JSON.stringify({ key: 240 }));
  const { host, root } = await show();
  const col = () => host.querySelectorAll<HTMLElement>("colgroup col")[1].style.width;
  expect(col()).toBe("240px");
  const grip = host.querySelector<HTMLElement>('[aria-label="Resize Key"]')!;
  grip.parentElement!.getBoundingClientRect = () => ({ width: 240 }) as DOMRect;
  act(() => void grip.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })));
  expect(col()).toBe("256px");
  expect(JSON.parse(localStorage.getItem("sub-qperator-field-columns") ?? "{}")).toEqual({ key: 256 });
  act(() => void grip.dispatchEvent(new MouseEvent("dblclick", { bubbles: true })));
  expect(col()).toBe("180px");
  act(() => root.unmount());
});

it("ignores a kept value that is not JSON", async () => {
  localStorage.setItem("sub-qperator-field-columns", "{oops");
  const { host, root } = await show();
  expect(host.querySelectorAll<HTMLElement>("colgroup col")[1].style.width).toBe("180px");
  act(() => root.unmount());
});
