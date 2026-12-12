// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { TypedOrderPage } from "./TypedOrderPage";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const field = { required: true, origin: "either", hint: "", values: [], table: null };
const profile = {
  hash: "h1",
  warnings: [],
  profile: {
    tables: [],
    fields: [
      { ...field, key: "customer_code", label: "Customer", type: "code", table: "customers", group: "Order" },
      { ...field, key: "load_date", label: "Load date", type: "date", group: "Load" },
      { ...field, key: "load_reference", label: "Load reference", type: "reference", group: "Load", required: false },
    ],
  },
};

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

function type(box: Element | null, text: string) {
  const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(box), "value")?.set;
  setter?.call(box, text);
  box?.dispatchEvent(new Event("input", { bubbles: true }));
}

afterEach(() => vi.unstubAllGlobals());

it("sends the typed boxes and the note, then opens the order they made", async () => {
  const fetch = vi.fn(async (url: string, _init?: RequestInit) => {
    const body = url === "/api/profile" ? profile : url === "/api/mails/typed" ? { mail_id: "m1", order_id: 12 } : [];
    return { ok: true, status: 200, text: async () => JSON.stringify(body) } as Response;
  });
  vi.stubGlobal("fetch", fetch);
  const router = createMemoryRouter(
    [
      { path: "/orders/new", element: <TypedOrderPage /> },
      { path: "/orders/:id", element: <p>The order</p> },
    ],
    { initialEntries: ["/orders/new"] },
  );
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<RouterProvider router={router} />);
    await tick();
  });
  const read = host.querySelector<HTMLButtonElement>(".btn--primary");
  expect(read?.disabled).toBe(true);
  expect(host.querySelector(".fb__req")).toBeNull();

  act(() => {
    type(host.querySelector("#f-customer_code"), " FRESHNL01 ");
    type(host.querySelector("#f-load_date"), "14-12-2026");
    type(host.querySelector("#typed-note"), " two reefers, fresh vegetables ");
  });
  expect(read?.disabled).toBe(false);
  await act(async () => {
    read?.click();
    await tick();
  });

  const [, init] = fetch.mock.calls.find(([url]) => url === "/api/mails/typed") ?? [];
  expect(init?.method).toBe("POST");
  expect(JSON.parse(String(init?.body))).toEqual({
    values: { customer_code: "FRESHNL01", load_date: "2026-12-14" },
    note: "two reefers, fresh vegetables",
  });
  expect(router.state.location.pathname).toBe("/orders/12");
  expect(document.querySelector("dialog[open]")).toBeNull();
  act(() => root.unmount());
  host.remove();
});
