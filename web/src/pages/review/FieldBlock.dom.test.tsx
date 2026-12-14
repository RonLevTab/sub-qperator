// @vitest-environment jsdom
// The review page names where each value came from: this mail, past orders, a list, a notice from an old mail.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { afterEach, beforeAll, expect, it, vi } from "vitest";

const env = vi.hoisted(() => ({ STATIC: true, BASE: "/", WRITE_DISABLED: "Runs in the Docker app" }));
vi.mock("../../lib/env", () => env);

const { ReviewPage } = await import("./ReviewPage");

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

beforeAll(() => {
  Element.prototype.scrollIntoView ??= () => {};
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

async function show(id: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      try {
        const text = readFileSync(join(process.cwd(), "public", url.split("?")[0]), "utf8");
        return { ok: true, status: 200, text: async () => text } as Response;
      } catch {
        return { ok: false, status: 404, text: async () => "" } as Response;
      }
    }),
  );
  const router = createMemoryRouter([{ path: "/orders/:id", element: <ReviewPage /> }], { initialEntries: [`/orders/${id}`] });
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<RouterProvider router={router} />);
    for (let i = 0; i < 6; i++) await tick();
  });
  return { host, root };
}

/** The source line under a field's box. */
const chip = (host: HTMLElement, key: string) => host.querySelector(`#f-${key}`)?.closest(".fb")?.querySelector(".src");

it("names the sources of demo order 11 in plain words", async () => {
  const { host, root } = await show("11");
  expect(host.querySelector(".review__error")).toBeNull();
  expect(chip(host, "customer_code")?.textContent).toBe("Customer list");
  expect(chip(host, "unload_site_code")?.textContent).toBe("Site list");
  expect(chip(host, "invoice_party_code")?.textContent).toBe("Past orders · 3 approved");
  expect(chip(host, "customer_reference")?.textContent).toBe("This mail");
  expect(chip(host, "load_time")?.textContent).toBe("Empty");
  act(() => root.unmount());
});

it("links the office from notice N23 to the notice, named by its sender and day", async () => {
  const { host, root } = await show("11");
  const office = chip(host, "office_code");
  expect(office?.tagName).toBe("A");
  expect(office?.textContent).toBe("Notice from an old mail · Scheldt Forwarding, 17 Nov");
  expect(office?.getAttribute("href")).toBe("/notices#N23");
  act(() => root.unmount());
});

it("shows none of the old source labels", async () => {
  const { host, root } = await show("11");
  const labels = [...host.querySelectorAll(".fb .src")].map((s) => s.textContent ?? "");
  expect(labels.length).toBeGreaterThan(10);
  for (const label of labels) expect(label).not.toMatch(/^(Mail|Directory|History|Notice ·)/);
  act(() => root.unmount());
});
