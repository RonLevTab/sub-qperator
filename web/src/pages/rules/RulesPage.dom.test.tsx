// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Rule, RulesOut } from "../../api/types";
import { RulesPage } from "./RulesPage";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const field = { required: true, origin: "either", hint: "", values: [], table: null };
const profile = {
  hash: "h1",
  warnings: [],
  profile: {
    tables: [],
    fields: [{ ...field, key: "equipment_type", label: "Equipment type", type: "enum", group: "Order" }],
  },
};

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

const rule = (over: Partial<Rule> = {}): Rule => ({
  id: "R1",
  field: "equipment_type",
  covers: "sites",
  codes: ["S001"],
  replaces: "13.6 TAUTLINER",
  value: "13.6 MEGA",
  starts: "2026-12-01",
  ends: null,
  state: "in_force",
  mail: "2026-11-20 | From: Site <a@genk.example> | Subject: Mega only",
  mail_id: "n1",
  quote: "mega trailers only at our Genk dock",
  later: "",
  note: "",
  flags: [],
  ...over,
});

const book = (rules: Rule[]): RulesOut => ({
  current: {
    id: 3,
    status: "ready",
    method: "whole",
    mails: 1234,
    mails_through: null,
    summary: "",
    error: null,
    usage: null,
    started_at: "2026-12-01T12:00:00+00:00",
    finished_at: "2026-12-01T12:03:00+00:00",
    rules,
  },
  building: false,
  stale: false,
  last_error: null,
});

async function show(rules: RulesOut) {
  const fetch = vi.fn(async (url: string, _init?: RequestInit) => {
    const body = url === "/api/profile" ? profile : url === "/api/notices" ? rules : [];
    return { ok: true, status: 200, text: async () => JSON.stringify(body) } as Response;
  });
  vi.stubGlobal("fetch", fetch);
  const router = createMemoryRouter([{ path: "/notices", element: <RulesPage /> }], { initialEntries: ["/notices"] });
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<RouterProvider router={router} />);
    await tick();
    await tick();
  });
  const button = [...host.querySelectorAll("button")].find((b) => /the mailbox/.test(b.textContent ?? ""));
  return { host, root, fetch, button };
}

it("lists each rule with its state, the value it replaces struck out, and its quote", async () => {
  const unchecked = rule({
    id: "R2",
    replaces: "",
    value: "13.6 REEFER",
    flags: [{ code: "quote_not_found", message: "The quote is not in that mail.", level: "warn" }],
  });
  const { host, root } = await show(book([rule(), unchecked]));
  const rows = [...host.querySelectorAll("tbody tr")];
  expect(rows).toHaveLength(2);
  const [first, second] = rows;
  expect(first.querySelector(".rules__id")?.textContent).toBe("R1");
  expect(first.textContent).toContain("Equipment type");
  expect(first.querySelector(".rules__old")?.textContent).toBe("13.6 TAUTLINER");
  expect(first.querySelector(".rules__new")?.textContent).toBe("13.6 MEGA");
  expect(first.querySelector(".rules__state")?.textContent).toBe("In force");
  expect(first.querySelector(".rules__quote")?.textContent).toBe("mega trailers only at our Genk dock");
  expect(first.querySelector(".rules__from")?.textContent).toContain("Site <a@genk.example>");
  expect(first.className).not.toContain("rules__row--off");
  expect(first.querySelector(".rules__flag")).toBeNull();
  expect(second.className).toContain("rules__row--off");
  expect(second.querySelector(".rules__flag")?.textContent).toBe("not checked: 1 issue");
  expect(second.querySelector(".rules__flag")?.getAttribute("title")).toBe("The quote is not in that mail.");
  expect(second.querySelector(".rules__old")).toBeNull();
  const tiles = [...host.querySelectorAll(".tile")].map((t) => t.textContent);
  expect(tiles).toContainEqual(expect.stringMatching(/^Notices in force1of 2 found/));
  act(() => root.unmount());
});

it("says there are no notices yet, and reading the mailbox posts", async () => {
  const empty: RulesOut = { current: null, building: false, stale: false, last_error: null };
  const { host, root, fetch, button } = await show(empty);
  expect(host.textContent).toContain("No notices yet.");
  expect(host.querySelector("table")).toBeNull();
  expect(button?.disabled).toBe(false);
  await act(async () => {
    button?.click();
    await tick();
  });
  const [, init] = fetch.mock.calls.find(([url, init]) => url === "/api/notices" && init?.method === "POST") ?? [];
  expect(init?.method).toBe("POST");
  act(() => root.unmount());
});

it("holds the button while building and shows the last failure", async () => {
  const { host, root, button } = await show({ current: null, building: true, stale: true, last_error: "the model is down" });
  expect(button?.disabled).toBe(true);
  expect(button?.textContent).toContain("Reading the mailbox");
  expect(host.querySelector(".alert")?.textContent).toBe("The last build failed: the model is down");
  act(() => root.unmount());
});

it("dates a rule from its mail heading, past the mail id in front of it", async () => {
  const mail = "[r00649] 2026-09-05T09:16 | From: Nadia <nadia@plant.example> | Subject: Docks";
  const { host, root } = await show(book([rule({ mail, mail_id: "r00649" })]));
  const from = host.querySelector(".rules__from")?.textContent ?? "";
  expect(from).toContain("05-09-2026");
  expect(from).not.toContain("[r00649]");
  act(() => root.unmount());
});

it("shows the source as the quote first, then the sender; the covers cell as a kind line and a codes line", async () => {
  const { host, root } = await show(book([rule({ codes: ["S001", "S002"], ends: "2026-12-31" })]));
  const row = host.querySelector("tbody tr")!;
  const source = row.querySelector(".rules__source")!;
  expect([...source.children].map((c) => c.className)).toEqual(["rules__quote", "rules__from"]);
  expect(row.querySelector(".rules__kind")?.textContent).toBe("Orders at");
  expect(row.querySelector(".rules__codes")?.textContent).toBe("S001, S002");
  const value = row.querySelector(".rules__old")!.parentElement!;
  expect([...value.children].map((c) => c.className)).toEqual(["rules__old", "rules__new"]);
  expect(row.querySelector(".rules__state")?.classList.contains("status")).toBe(true);
  expect(row.querySelector(".rules__state")?.classList.contains("rules__state--in_force")).toBe(true);
  expect(row.querySelector(".rules__until")?.textContent).toBe("to 31-12-2026");
  act(() => root.unmount());
});

it("names a rule with no state in force on its chip", async () => {
  const { host, root } = await show(book([rule({ state: undefined as unknown as Rule["state"] })]));
  const state = host.querySelector(".rules__state");
  expect(state?.textContent).toBe("In force");
  expect(state?.classList.contains("rules__state--in_force")).toBe(true);
  act(() => root.unmount());
});

describe("the filter chips", () => {
  const rules = () => [
    rule({ id: "R1" }),
    rule({ id: "R2", field: "load_window" }),
    rule({ id: "R3", field: "load_window" }),
  ];
  const chips = (host: HTMLElement) => [...host.querySelectorAll<HTMLButtonElement>('[role="group"][aria-label="Show notices for"] button')];
  const ids = (host: HTMLElement) => [...host.querySelectorAll("tbody .rules__id")].map((c) => c.textContent);

  it("offer All with the count, then one chip per field with its count, All pressed", async () => {
    const { host, root } = await show(book(rules()));
    const [all, ...rest] = chips(host);
    expect(all.textContent).toBe("All 3");
    expect(all.getAttribute("aria-pressed")).toBe("true");
    expect(rest.map((c) => c.textContent)).toEqual(["Equipment type 1", "load_window 2"]);
    expect(rest.every((c) => c.getAttribute("aria-pressed") === "false")).toBe(true);
    expect(ids(host)).toEqual(["R1", "R2", "R3"]);
    act(() => root.unmount());
  });

  it("show only the pressed field's notices, and All shows every one again", async () => {
    const { host, root } = await show(book(rules()));
    act(() => chips(host)[2].click());
    expect(ids(host)).toEqual(["R2", "R3"]);
    expect(chips(host)[2].getAttribute("aria-pressed")).toBe("true");
    expect(chips(host)[0].getAttribute("aria-pressed")).toBe("false");
    // the counts stay those of every notice
    expect(chips(host).map((c) => c.textContent)).toEqual(["All 3", "Equipment type 1", "load_window 2"]);
    act(() => chips(host)[1].click());
    expect(ids(host)).toEqual(["R1"]);
    act(() => chips(host)[0].click());
    expect(ids(host)).toEqual(["R1", "R2", "R3"]);
    expect(chips(host)[0].getAttribute("aria-pressed")).toBe("true");
    act(() => root.unmount());
  });
});
