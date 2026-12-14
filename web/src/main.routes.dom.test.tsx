// @vitest-environment jsdom
// The top bar dropped What changed and Results; their addresses still open the pages.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act } from "react";
import { RouterProvider, createMemoryRouter, type RouteObject } from "react-router-dom";
import { afterEach, beforeAll, expect, it, vi } from "vitest";

const env = vi.hoisted(() => ({ STATIC: true, BASE: "/", WRITE_DISABLED: "Runs in the Docker app" }));
vi.mock("./lib/env", () => env);

// main.tsx builds its router and mounts it on import: keep the routes, mount nothing
const seen = vi.hoisted(() => ({ routes: [] as unknown[] }));
vi.mock("react-router-dom", async (load) => {
  const real = await load<typeof import("react-router-dom")>();
  const keep = (routes: unknown[]) => {
    seen.routes = routes;
    return real.createMemoryRouter(routes as RouteObject[]);
  };
  return { ...real, createHashRouter: keep, createBrowserRouter: keep };
});
vi.mock("react-dom/client", async (load) => {
  const real = await load<typeof import("react-dom/client")>();
  return { ...real, createRoot: () => ({ render: () => {}, unmount: () => {} }) };
});

// the test mounts with the real one
const { createRoot: realCreateRoot } = await vi.importActual<typeof import("react-dom/client")>("react-dom/client");

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

beforeAll(async () => {
  Element.prototype.scrollIntoView ??= () => {};
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  const root = document.createElement("div");
  root.id = "root";
  document.body.append(root);
  await import("./main");
});

afterEach(() => {
  vi.unstubAllGlobals();
  for (const el of [...document.body.children]) if (el.id !== "root") el.remove();
});

async function show(path: string) {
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
  const router = createMemoryRouter(seen.routes as RouteObject[], { initialEntries: [path] });
  const host = document.createElement("div");
  document.body.append(host);
  const root = realCreateRoot(host);
  await act(async () => {
    root.render(<RouterProvider router={router} />);
    for (let i = 0; i < 6; i++) await tick();
  });
  return { host, root, router };
}

const tabs = (host: HTMLElement) => [...host.querySelectorAll('nav[aria-label="Main"] a')].map((a) => a.textContent?.trim());

it("still opens /changes and /results, under a top bar of three tabs", async () => {
  for (const path of ["/changes", "/results"]) {
    const { host, root, router } = await show(path);
    expect(router.state.location.pathname).toBe(path);
    expect(tabs(host)).toEqual(["Orders", "Notices", "Settings"]);
    expect(host.querySelector(".app__main")?.childElementCount).toBeGreaterThan(0);
    act(() => root.unmount());
  }
});

it("opens the What changed page on /changes and the Results page on /results", async () => {
  for (const [path, page] of [["/changes", ".changes"], ["/results", ".results"]]) {
    const { host, root } = await show(path);
    expect(host.querySelector(page)).not.toBeNull();
    act(() => root.unmount());
  }
});
