// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { afterEach, beforeAll, expect, it, vi } from "vitest";
import type { OrderField } from "../../api/types";
import { ApproveDialog } from "./dialogs";
import { ReviewPage } from "./ReviewPage";
import type { Warning } from "./useReviewForm";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

beforeAll(() => {
  Element.prototype.scrollIntoView ??= () => {};
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.removeAttribute("open");
  };
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

const field = (key: string, label: string) => ({ key, label }) as OrderField;
const EMPTY = { code: "required_empty", message: "A mandatory field is empty.", level: "warn" };
const NOT_IN_MAIL = { code: "quote_not_found", message: "The quote is not in the mail.", level: "warn" };
const warn = (f: OrderField, flag: typeof EMPTY) => ({ field: f, flag }) as Warning;

function render(warnings: Warning[]) {
  const onApprove = vi.fn();
  const onClose = vi.fn();
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() => root.render(<ApproveDialog warnings={warnings} onClose={onClose} onApprove={onApprove} />));
  const buttons = [...host.querySelectorAll("button")];
  return { host, root, onApprove, onClose, buttons, title: host.querySelector(".dialog__title")?.textContent };
}

it("with a mandatory field empty it asks to fill it first and offers no way to approve", () => {
  const { root, buttons, title, onApprove, onClose } = render([warn(field("customer_reference", "Customer reference"), EMPTY)]);
  expect(title).toBe("Fill 1 mandatory field first");
  expect(buttons.map((b) => b.textContent)).toEqual(["Keep reviewing"]);
  for (const b of buttons) act(() => b.click());
  expect(onApprove).not.toHaveBeenCalled();
  expect(onClose).toHaveBeenCalled();
  act(() => root.unmount());
});

it("counts only the empty mandatory fields, and still blocks when other flags are mixed in", () => {
  const { root, host, buttons, title, onApprove } = render([
    warn(field("customer_reference", "Customer reference"), EMPTY),
    warn(field("load_date", "Load date"), EMPTY),
    warn(field("equipment_type", "Equipment type"), NOT_IN_MAIL),
  ]);
  expect(title).toBe("Fill 2 mandatory fields first");
  expect(buttons.map((b) => b.textContent)).toEqual(["Keep reviewing"]);
  expect(host.textContent).not.toContain("Approve anyway");
  expect(host.querySelectorAll(".flaglist li")).toHaveLength(3);
  for (const b of buttons) act(() => b.click());
  expect(onApprove).not.toHaveBeenCalled();
  act(() => root.unmount());
});

it("with only other flags it asks, and Approve anyway approves", () => {
  const { root, buttons, title, onApprove } = render([
    warn(field("equipment_type", "Equipment type"), NOT_IN_MAIL),
    warn(field("load_site_code", "Load site"), NOT_IN_MAIL),
  ]);
  expect(title).toBe("Approve with 2 open flags?");
  expect(buttons.map((b) => b.textContent)).toEqual(["Keep reviewing", "Approve anyway"]);
  act(() => buttons[1].click());
  expect(onApprove).toHaveBeenCalledTimes(1);
  act(() => root.unmount());
});

it("is closed with no warnings", () => {
  const { root, host } = render([]);
  expect(host.querySelector("dialog[open]")).toBeNull();
  expect(host.querySelector(".dialog__title")).toBeNull();
  act(() => root.unmount());
});

it("on the review page, Approve with a mandatory field empty opens the dialog with no Approve anyway and sends nothing", async () => {
  // Demo order 1 is at review with its mandatory customer reference empty.
  const order = readFileSync(join(process.cwd(), "public", "demo", "api", "orders", "1.json"), "utf8");
  const fetch = vi.fn(async (url: string, _init?: RequestInit) => {
    const text = url === "/api/orders/1" ? order : url === "/api/health" ? JSON.stringify({ ok: true, llm: "live" }) : "[]";
    return { ok: true, status: 200, text: async () => text } as Response;
  });
  vi.stubGlobal("fetch", fetch);
  const router = createMemoryRouter([{ path: "/orders/:id", element: <ReviewPage /> }], { initialEntries: ["/orders/1"] });
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<RouterProvider router={router} />);
    for (let i = 0; i < 4; i++) await tick();
  });
  const approve = [...host.querySelectorAll<HTMLButtonElement>(".abar button")].find((b) => /^Approve/.test(b.textContent ?? ""));
  expect(approve?.disabled).toBe(false);
  await act(async () => {
    approve?.click();
    await tick();
  });
  const dialog = host.querySelector("dialog[open]");
  expect(dialog?.querySelector(".dialog__title")?.textContent).toBe("Fill 1 mandatory field first");
  const actions = [...(dialog?.querySelectorAll("button") ?? [])].map((b) => b.textContent);
  expect(actions).toEqual(["Keep reviewing"]);

  // Ctrl+Enter is the other way to approve: it is held while the dialog is open, and asks again once it is shut.
  await act(async () => {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", ctrlKey: true, bubbles: true }));
    await tick();
  });
  await act(async () => {
    dialog?.querySelector<HTMLButtonElement>("button")?.click();
    await tick();
  });
  expect(host.querySelector("dialog[open]")).toBeNull();
  await act(async () => {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", ctrlKey: true, bubbles: true }));
    await tick();
  });
  expect(host.querySelector("dialog[open] .dialog__title")?.textContent).toBe("Fill 1 mandatory field first");

  expect(fetch.mock.calls.some(([url, init]) => /\/approve$/.test(url) || init?.method === "POST")).toBe(false);
  act(() => root.unmount());
});
