// @vitest-environment jsdom
// The static demo never asks for a key: no page of it has a box a key could be typed into.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { afterEach, beforeAll, expect, it, vi } from "vitest";

const env = vi.hoisted(() => ({ STATIC: true, BASE: "/", WRITE_DISABLED: "Runs in the Docker app" }));
vi.mock("../lib/env", () => env);

const { OrdersPage } = await import("./orders/OrdersPage");
const { NewOrderDialog } = await import("./orders/NewOrderDialog");
const { SettingsPage } = await import("./settings/SettingsPage");
const { ReviewPage } = await import("./review/ReviewPage");

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

beforeAll(() => {
  // jsdom has no layout: the page scrolls rows and watches sizes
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

const requested: string[] = [];

/** The static export under public/, as the static build reads it. */
function serve() {
  requested.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      requested.push(url);
      try {
        const text = readFileSync(join(process.cwd(), "public", url.split("?")[0]), "utf8");
        return { ok: true, status: 200, text: async () => text } as Response;
      } catch {
        return { ok: false, status: 404, text: async () => "" } as Response;
      }
    }),
  );
}

async function show(path: string, routes: { path: string; element: React.ReactNode }[]) {
  serve();
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<RouterProvider router={router} />);
    for (let i = 0; i < 6; i++) await tick();
  });
  return { host, root };
}

const KEY = /api[\s_-]*key|subq[\s_-]*key|secret|token/i;

/** Every box on the page that asks for a key: a password box, or a box whose label or placeholder names a key. */
function keyBoxes(host: HTMLElement): string[] {
  const found: string[] = [];
  for (const box of host.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input, textarea")) {
    const labels = [...(box.labels ?? [])].map((l) => l.textContent ?? "");
    const named = [box.getAttribute("aria-label"), box.getAttribute("placeholder"), box.name, box.id, ...labels];
    const by = box.getAttribute("aria-labelledby");
    if (by) named.push(...by.split(/\s+/).map((id) => document.getElementById(id)?.textContent ?? ""));
    if (box.getAttribute("type") === "password" || named.some((n) => n && KEY.test(n))) found.push(box.outerHTML);
  }
  for (const label of host.querySelectorAll("label")) if (KEY.test(label.textContent ?? "")) found.push(label.outerHTML);
  return found;
}

it("the static Orders page, with its New order dialog, has no key box", async () => {
  const { host, root } = await show("/", [
    {
      path: "/",
      element: (
        <>
          <OrdersPage />
          <NewOrderDialog open onClose={() => {}} onAdded={() => {}} />
        </>
      ),
    },
  ]);
  expect(host.querySelectorAll("tbody tr").length).toBeGreaterThan(0);
  const tiles = [...host.querySelectorAll('section[aria-label="This desk at a glance"] .kpi')].map((t) =>
    [".kpi__label", ".kpi__value", ".kpi__note"].map((c) => t.querySelector(c)?.textContent),
  );
  expect(tiles).toEqual([
    ["Orders", "40", "from 13 mails"],
    ["To review", "40", "0 approved"],
    ["Fields filled", "91%", "52% from the desk's habit"],
    ["Tokens per mail", "38K", "58% from the cache"],
    ["Time per mail", "393 s", "one Savant request"],
    ["Cost per order", "$0.003", "$0.12 in all"],
  ]);
  expect(host.querySelector("dialog[open]")).not.toBeNull();
  expect(host.querySelector("input")).not.toBeNull();
  expect(keyBoxes(host)).toEqual([]);
  expect(requested.every((u) => u.startsWith("/demo/"))).toBe(true);
  act(() => root.unmount());
});

for (const section of ["fields", "data", "connectors", "advanced"]) {
  it(`the static Settings page, ${section}, has no key box`, async () => {
    const { host, root } = await show(`/settings/${section}`, [
      { path: "/settings/:section", element: <SettingsPage /> },
    ]);
    expect(host.querySelector(".settings__sample")).not.toBeNull();
    expect(host.querySelector(".settings__body")?.childElementCount).toBeGreaterThan(0);
    expect(host.querySelector(".loader")).toBeNull();
    expect(keyBoxes(host)).toEqual([]);
    act(() => root.unmount());
  });
}

for (const id of ["1", "13", "14"]) {
  it(`the static review page of order ${id} has no key box`, async () => {
    const { host, root } = await show(`/orders/${id}`, [{ path: "/orders/:id", element: <ReviewPage /> }]);
    expect(host.querySelector(".review__error")).toBeNull();
    expect(host.querySelector(".loader")).toBeNull();
    expect(host.querySelector("input, textarea")).not.toBeNull();
    expect(keyBoxes(host)).toEqual([]);
    expect(host.textContent).not.toMatch(/SUBQ_API_KEY/);
    act(() => root.unmount());
  });
}

it("the static Settings page, advanced, shows Outputs and Model together", async () => {
  const { host, root } = await show("/settings/advanced", [{ path: "/settings/:section", element: <SettingsPage /> }]);
  const titles = [...host.querySelectorAll(".settings__body .sect__head h1")].map((h) => h.textContent);
  expect(titles).toEqual(["Outputs", "Model"]);
  act(() => root.unmount());
});

it("the static Settings page, data, names each table's role as Past orders or List", async () => {
  const { host, root } = await show("/settings/data", [{ path: "/settings/:section", element: <SettingsPage /> }]);
  const roles = [...host.querySelectorAll(".dtable tbody tr")].map((tr) => [
    tr.querySelector(".dtable__name")?.textContent,
    tr.children[1]?.textContent,
  ]);
  expect(roles).toEqual([
    ["orders", "Past orders"],
    ["customers", "List"],
    ["sites", "List"],
    ["offices", "List"],
    ["departments", "List"],
  ]);
  expect(host.querySelector(".dtable")?.textContent).not.toMatch(/History|Directory/);
  act(() => root.unmount());
});
