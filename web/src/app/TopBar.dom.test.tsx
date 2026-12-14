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

it("lists only Orders, Notices and Settings", () => {
  const { host, root } = show("/");
  expect(tabs(host).map((a) => a.textContent?.trim())).toEqual(["Orders", "Notices", "Settings"]);
  expect(tabs(host).map((a) => a.getAttribute("href"))).toEqual(["/", "/notices", "/settings"]);
  act(() => root.unmount());
});

it("has no tab for What changed, Results or Analytics", () => {
  const { host, root } = show("/");
  const hrefs = tabs(host).map((a) => a.getAttribute("href"));
  for (const gone of ["/changes", "/results", "/analytics"]) expect(hrefs).not.toContain(gone);
  expect(host.textContent).not.toContain("What changed");
  expect(host.textContent).not.toContain("Results");
  act(() => root.unmount());
});

it("marks no tab on /changes or /results, which still open without one", () => {
  for (const path of ["/changes", "/results"]) {
    const { host, root } = show(path);
    expect(tabs(host).filter((a) => a.getAttribute("aria-current") === "page")).toEqual([]);
    act(() => root.unmount());
  }
});

it("marks Orders as the page shown on /", () => {
  const { host, root } = show("/");
  expect(tabs(host)[0].getAttribute("aria-current")).toBe("page");
  act(() => root.unmount());
});
