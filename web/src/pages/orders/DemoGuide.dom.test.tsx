// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeAll, expect, it, vi } from "vitest";

const env = vi.hoisted(() => ({ STATIC: true, BASE: "/", WRITE_DISABLED: "Runs in the Docker app" }));
vi.mock("../../lib/env", () => env);

const { OrdersPage } = await import("./OrdersPage");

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
  env.STATIC = true;
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

/** Static mode reads the recorded export under public/; the app reads /api, answered with an empty list. */
function serve() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url.startsWith("/demo/")) {
        try {
          const text = readFileSync(join(process.cwd(), "public", url.split("?")[0]), "utf8");
          return { ok: true, status: 200, text: async () => text } as Response;
        } catch {
          return { ok: false, status: 404, text: async () => "" } as Response;
        }
      }
      const body = url.startsWith("/api/orders") ? { items: [], counts: {}, total: 0 } : {};
      return { ok: true, status: 200, text: async () => JSON.stringify(body) } as Response;
    }),
  );
}

async function show() {
  serve();
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(
      <MemoryRouter>
        <OrdersPage />
      </MemoryRouter>,
    );
    await tick();
    await tick();
  });
  return { host, root };
}

it("shows the guide above the toolbar in static mode, with its three steps", async () => {
  const { host, root } = await show();
  const guide = host.querySelector('[aria-label="How to use this demo"]');
  expect(guide).not.toBeNull();
  const steps = [...(guide?.querySelectorAll("ol > li") ?? [])];
  expect(steps).toHaveLength(3);
  expect(steps.map((s) => s.querySelector("strong")?.textContent)).toEqual([
    "Look.",
    "Read your own mail.",
    "Use it on your desk.",
  ]);
  const codes = [...(guide?.querySelectorAll("code") ?? [])].map((c) => c.textContent);
  expect(codes).toContain(".env");
  expect(codes).toContain("docker compose up");
  expect(steps[1].textContent).toContain("SubQ key");
  expect(steps[1].textContent).toContain("stays on your machine");
  // above the toolbar
  const toolbar = host.querySelector(".otool");
  expect(toolbar).not.toBeNull();
  expect(guide!.compareDocumentPosition(toolbar!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  // the recorded orders are listed under it
  expect(host.querySelectorAll("tbody tr").length).toBeGreaterThan(0);
  act(() => root.unmount());
});

it("shows no guide outside static mode", async () => {
  env.STATIC = false;
  const { host, root } = await show();
  expect(host.querySelector('[aria-label="How to use this demo"]')).toBeNull();
  expect(host.querySelector(".guide")).toBeNull();
  expect(host.textContent).not.toContain("docker compose up");
  expect(host.querySelector(".otool")).not.toBeNull();
  act(() => root.unmount());
});
