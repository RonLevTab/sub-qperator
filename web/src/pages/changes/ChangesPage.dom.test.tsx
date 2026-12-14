// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { ChangesOut } from "../../api/types";
import { HealthProvider } from "../../app/health";
import { ChangesPage } from "./ChangesPage";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const field = { required: true, origin: "either", hint: "", values: [], table: null };
const profile = {
  hash: "h1",
  warnings: [],
  profile: {
    tables: [],
    fields: [{ ...field, key: "equipment_type", label: "Equipment type", type: "code", group: "Order" }],
  },
};

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

type Llm = "live" | "replay" | "none";

async function show(changes: ChangesOut, llm: Llm = "live") {
  const fetch = vi.fn(async (url: string, _init?: RequestInit) => {
    const body =
      url === "/api/profile" ? profile : url === "/api/changes" ? changes : url === "/api/health" ? { ok: true, llm } : [];
    return { ok: true, status: 200, text: async () => JSON.stringify(body) } as Response;
  });
  vi.stubGlobal("fetch", fetch);
  const router = createMemoryRouter(
    [
      {
        path: "/changes",
        element: (
          <HealthProvider>
            <ChangesPage />
          </HealthProvider>
        ),
      },
    ],
    { initialEntries: ["/changes"] },
  );
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<RouterProvider router={router} />);
    await tick();
    await tick();
  });
  const button = [...host.querySelectorAll("button")].find((b) => /the desk/.test(b.textContent ?? ""));
  return { host, root, fetch, button };
}

it("shows a change by the field's label, with its customer, values, day and orders", async () => {
  const { host, root } = await show({
    reports: [
      {
        field: "equipment_type",
        summary: "",
        usage: { prompt_tokens: 120000, cached_tokens: 0, completion_tokens: 900, reasoning_tokens: 0, latency_ms: 0, attempts: 1, cost_usd: 0 },
        error: null,
        changes: [
          {
            customer_code: "FRESHNL01",
            customer_name: "Fresh Foods NL",
            scope: "every route",
            old: "45FT SWAP",
            new: "45FT BOX",
            since: "2026-10-19",
            last_old_order: "958101",
            first_new_order: "958240",
            note: "",
            flags: [],
          },
        ],
      },
    ],
    fields: ["equipment_type"],
    orders: 12345,
    at: null,
    running: false,
  });
  const text = host.textContent ?? "";
  expect(host.querySelector("h2")?.textContent).toContain("Equipment type");
  expect(text).not.toContain("equipment_type");
  expect(host.querySelector(".changes__name")?.textContent).toBe("Fresh Foods NL");
  expect(host.querySelector(".changes__code")?.textContent).toBe("FRESHNL01");
  expect(host.querySelector(".changes__old")?.textContent).toBe("45FT SWAP");
  expect(host.querySelector(".changes__new")?.textContent).toBe("45FT BOX");
  expect(text).toContain("19-10-2026");
  expect(host.querySelector(".changes__orders")?.textContent).toMatch(/958101.*then.*958240/);
  const tiles = [...host.querySelectorAll(".tile")].map((t) => t.textContent);
  expect(tiles).toContainEqual(expect.stringMatching(/^Changes found1over 1 fields/));
  expect(tiles).toContainEqual(expect.stringMatching(/^Past orders read12,345/));
  act(() => root.unmount());
});

it("says it was not asked yet, and offers to ask", async () => {
  const { host, root, fetch, button } = await show({ reports: [], fields: [], orders: 0, at: null, running: false });
  expect(host.textContent).toContain("Not asked yet.");
  expect(host.querySelector(".tile")).toBeNull();
  expect(button?.textContent).toContain("Ask the desk");
  expect(button?.disabled).toBe(false);
  await act(async () => {
    button?.click();
    await tick();
  });
  const [, init] = fetch.mock.calls.find(([url, init]) => url === "/api/changes" && init?.method === "POST") ?? [];
  expect(init?.method).toBe("POST");
  act(() => root.unmount());
});

it("holds the button while the desk is being asked", async () => {
  const { root, button } = await show({ reports: [], fields: [], orders: 0, at: null, running: true });
  expect(button?.disabled).toBe(true);
  expect(button?.textContent).toContain("Asking the desk");
  act(() => root.unmount());
});

for (const llm of ["replay", "none"] as const) {
  it(`with no key (${llm}) the button is off and says it needs the SubQ key`, async () => {
    const { host, root, fetch, button } = await show({ reports: [], fields: [], orders: 0, at: null, running: false }, llm);
    expect(button?.textContent).toContain("Ask the desk");
    expect(button?.disabled).toBe(true);
    expect(button?.title).toBe("Needs your SubQ key in .env");
    expect(host.textContent).toContain("Not asked yet.");
    expect(host.textContent).toMatch(/needs your SubQ key.*\.env/);
    expect(host.textContent).not.toContain("Ask the desk to read its whole history.");
    await act(async () => {
      button?.click();
      await tick();
    });
    expect(fetch.mock.calls.some(([url, init]) => url === "/api/changes" && init?.method === "POST")).toBe(false);
    act(() => root.unmount());
  });
}

it("with a live model the button is on, has no key hint, and the empty state invites asking", async () => {
  const { host, root, button } = await show({ reports: [], fields: [], orders: 0, at: null, running: false }, "live");
  expect(button?.disabled).toBe(false);
  expect(button?.title).toBe("");
  expect(host.textContent).toContain("Ask the desk to read its whole history.");
  expect(host.textContent).not.toMatch(/SubQ key/);
  act(() => root.unmount());
});

it("still shows existing reports when there is no key", async () => {
  const { host, root, button } = await show(
    {
      reports: [
        {
          field: "equipment_type",
          summary: "",
          usage: { prompt_tokens: 1, cached_tokens: 0, completion_tokens: 1, reasoning_tokens: 0, latency_ms: 0, attempts: 1, cost_usd: 0 },
          error: null,
          changes: [
            {
              customer_code: "FRESHNL01",
              customer_name: "Fresh Foods NL",
              scope: "every route",
              old: "45FT SWAP",
              new: "45FT BOX",
              since: "2026-10-19",
              last_old_order: "958101",
              first_new_order: "958240",
              note: "",
              flags: [],
            },
          ],
        },
      ],
      fields: ["equipment_type"],
      orders: 10,
      at: null,
      running: false,
    },
    "replay",
  );
  expect(host.querySelector("h2")?.textContent).toContain("Equipment type");
  expect(host.querySelector(".changes__new")?.textContent).toBe("45FT BOX");
  expect(host.textContent).not.toContain("Not asked yet.");
  expect(button?.disabled).toBe(true);
  act(() => root.unmount());
});
