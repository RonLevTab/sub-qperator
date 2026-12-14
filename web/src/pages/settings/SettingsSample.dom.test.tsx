// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const env = vi.hoisted(() => ({ STATIC: true, BASE: "/", WRITE_DISABLED: "Runs in the Docker app" }));
vi.mock("../../lib/env", () => env);
// each section reads the server: a stub keeps this test on the page's own frame
vi.mock("./FieldsSection", () => ({ FieldsSection: () => <p>Fields section</p> }));
vi.mock("./DataSection", () => ({ DataSection: () => <p>Data section</p> }));
vi.mock("./ConnectorsSection", () => ({ ConnectorsSection: () => <p>Connectors section</p> }));
vi.mock("./OutputsSection", () => ({ OutputsSection: () => <p>Outputs section</p> }));
vi.mock("./ModelSection", () => ({ ModelSection: () => <p>Model section</p> }));

const { SettingsPage } = await import("./SettingsPage");

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

afterEach(() => {
  env.STATIC = true;
  document.body.innerHTML = "";
});

let at = "";

/** Where the router sits after the page has rendered. */
function Where() {
  at = useLocation().pathname;
  return null;
}

async function show(section = "fields") {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[`/settings/${section}`]}>
        <Where />
        <Routes>
          <Route path="/settings/:section" element={<SettingsPage />} />
        </Routes>
      </MemoryRouter>,
    );
  });
  return { host, root };
}

const tabs = (host: HTMLElement) =>
  [...host.querySelectorAll<HTMLAnchorElement>('nav[aria-label="Settings"] a')].map((a) => [a.textContent?.trim(), a.getAttribute("href")]);

it("says these are the sample desk's settings, read-only, in static mode", async () => {
  const { host, root } = await show();
  const note = host.querySelector(".settings__sample");
  expect(note?.tagName).toBe("P");
  expect(note?.textContent).toContain("sample desk's settings, read-only");
  expect(note?.textContent).toContain("your own key");
  expect(host.textContent).toContain("Fields section");
  act(() => root.unmount());
});

it("keeps the note on every section in static mode", async () => {
  for (const section of ["data", "connectors", "advanced"]) {
    const { host, root } = await show(section);
    expect(host.querySelector(".settings__sample")).not.toBeNull();
    expect(host.querySelector(".settings__body")?.textContent).not.toBe("");
    act(() => root.unmount());
  }
});

it("has four sections: Fields, Data, Connectors, Advanced", async () => {
  const { host, root } = await show();
  expect(tabs(host)).toEqual([
    ["Fields", "/settings/fields"],
    ["Data", "/settings/data"],
    ["Connectors", "/settings/connectors"],
    ["Advanced", "/settings/advanced"],
  ]);
  act(() => root.unmount());
});

it("shows each of the first three sections on its own", async () => {
  for (const [section, text] of [
    ["fields", "Fields section"],
    ["data", "Data section"],
    ["connectors", "Connectors section"],
  ]) {
    const { host, root } = await show(section);
    expect(host.querySelector(".settings__body")?.textContent).toBe(text);
    expect(at).toBe(`/settings/${section}`);
    act(() => root.unmount());
  }
});

it("shows Outputs and then Model together under Advanced", async () => {
  const { host, root } = await show("advanced");
  expect(at).toBe("/settings/advanced");
  expect([...(host.querySelector(".settings__body")?.children ?? [])].map((c) => c.textContent)).toEqual([
    "Outputs section",
    "Model section",
  ]);
  expect(host.querySelector('nav[aria-label="Settings"] a[href="/settings/advanced"]')?.className).toContain("ctab--on");
  act(() => root.unmount());
});

it("sends the old Outputs and Model addresses to Advanced", async () => {
  for (const old of ["outputs", "model"]) {
    const { host, root } = await show(old);
    expect(at).toBe("/settings/advanced");
    expect(host.querySelector(".settings__body")?.textContent).toBe("Outputs sectionModel section");
    act(() => root.unmount());
  }
});

it("sends an unknown section to Fields", async () => {
  for (const unknown of ["nope", "Advanced", "history", "constructor", "toString"]) {
    const { host, root } = await show(unknown);
    expect(at).toBe("/settings/fields");
    expect(host.querySelector(".settings__body")?.textContent).toBe("Fields section");
    act(() => root.unmount());
  }
});

it("says nothing of a sample desk outside static mode", async () => {
  env.STATIC = false;
  const { host, root } = await show();
  expect(host.querySelector(".settings__sample")).toBeNull();
  expect(host.textContent).not.toContain("sample desk");
  expect(host.textContent).toContain("Fields section");
  act(() => root.unmount());
});
