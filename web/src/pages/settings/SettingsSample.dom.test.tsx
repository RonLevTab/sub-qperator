// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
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

async function show(section = "fields") {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[`/settings/${section}`]}>
        <Routes>
          <Route path="/settings/:section" element={<SettingsPage />} />
        </Routes>
      </MemoryRouter>,
    );
  });
  return { host, root };
}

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
  for (const section of ["data", "connectors", "outputs", "model"]) {
    const { host, root } = await show(section);
    expect(host.querySelector(".settings__sample")).not.toBeNull();
    expect(host.textContent?.toLowerCase()).toContain(`${section} section`);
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
