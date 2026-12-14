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

it("lists Orders, Notices, What changed, Settings and Results, with no Analytics tab", () => {
  const { host, root } = show("/");
  expect(tabs(host).map((a) => a.textContent?.trim())).toEqual(["Orders", "Notices", "What changed", "Settings", "Results"]);
  expect(tabs(host)[0].getAttribute("href")).toBe("/");
  expect(tabs(host).some((a) => a.getAttribute("href") === "/analytics")).toBe(false);
  act(() => root.unmount());
});

it("marks Orders as the page shown on /", () => {
  const { host, root } = show("/");
  expect(tabs(host)[0].getAttribute("aria-current")).toBe("page");
  act(() => root.unmount());
});
