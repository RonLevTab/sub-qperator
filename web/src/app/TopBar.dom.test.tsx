// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it } from "vitest";
import { TopBar } from "./TopBar";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

afterEach(() => {
  document.body.innerHTML = "";
});

function show(path: string) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() =>
    root.render(
      <MemoryRouter initialEntries={[path]}>
        <TopBar />
      </MemoryRouter>,
    ),
  );
  return { host, root };
}

const tabs = (host: HTMLElement) => [...host.querySelectorAll<HTMLAnchorElement>('nav[aria-label="Main"] a')];

it("lists Analytics first, before Orders", () => {
  const { host, root } = show("/");
  expect(tabs(host).map((a) => a.textContent?.trim())).toEqual(["Analytics", "Orders", "Notices", "What changed", "Settings", "Results"]);
  expect(tabs(host)[0].getAttribute("href")).toBe("/analytics");
  act(() => root.unmount());
});

it("marks Analytics, not Orders, as the page shown on /analytics", () => {
  const { host, root } = show("/analytics");
  const [analytics, orders] = tabs(host);
  expect(analytics.getAttribute("aria-current")).toBe("page");
  expect(orders.getAttribute("aria-current")).toBeNull();
  act(() => root.unmount());
});
