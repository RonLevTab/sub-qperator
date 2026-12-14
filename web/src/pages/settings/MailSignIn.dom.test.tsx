// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { MailAccount } from "../../api/types";
import { MailSignIn } from "./MailSignIn";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const account = (over: Partial<MailAccount> & Pick<MailAccount, "provider" | "label">): MailAccount => ({
  configured: true,
  client_id_env: over.provider === "microsoft" ? "SUB_QPERATOR_MS_CLIENT_ID" : "SUB_QPERATOR_GOOGLE_CLIENT_ID",
  connected: false,
  address: null,
  connector: null,
  ...over,
});
const outlook = account({ provider: "microsoft", label: "Outlook" });
const gmail = account({ provider: "google", label: "Gmail" });

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

type Reply = { status?: number; body: unknown };

async function show(accounts: MailAccount[], url = "/settings/connectors", replies: Record<string, Reply> = {}) {
  const fetch = vi.fn(async (path: string, _init?: RequestInit) => {
    const reply = replies[path] ?? { body: accounts };
    const status = reply.status ?? 200;
    return { ok: status < 400, status, text: async () => JSON.stringify(reply.body) } as Response;
  });
  vi.stubGlobal("fetch", fetch);
  const onChanged = vi.fn();
  const router = createMemoryRouter([{ path: "/settings/connectors", element: <MailSignIn onChanged={onChanged} /> }], {
    initialEntries: [url],
  });
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<RouterProvider router={router} />);
    await tick();
  });
  const button = (text: RegExp) => [...host.querySelectorAll("button")].find((b) => text.test(b.textContent ?? ""));
  const click = async (b?: HTMLButtonElement) =>
    act(async () => {
      b?.click();
      await tick();
      await tick();
    });
  return { host, root, fetch, router, onChanged, button, click };
}

it("offers a button per provider and connects through the provider's page", async () => {
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, assign });
  const { fetch, button, click, root } = await show([outlook, gmail], undefined, {
    "/api/oauth/google/start": { body: { url: "https://accounts.google.example/auth?state=s" } },
  });
  expect(fetch).toHaveBeenCalledWith("/api/oauth", { method: "GET" });
  expect(button(/Connect Outlook/)?.disabled).toBe(false);
  await click(button(/Connect Gmail/));
  expect(fetch).toHaveBeenCalledWith("/api/oauth/google/start", { method: "GET" });
  expect(assign).toHaveBeenCalledWith("https://accounts.google.example/auth?state=s");
  act(() => root.unmount());
});

it("disables an unconfigured provider and names its client-id variable", async () => {
  const { host, button, root } = await show([outlook, { ...gmail, configured: false }]);
  expect(button(/Connect Gmail/)?.disabled).toBe(true);
  expect(button(/Connect Outlook/)?.disabled).toBe(false);
  const hint = host.querySelector(".signin__hint")?.textContent ?? "";
  expect(hint).toContain("Gmail needs");
  expect(hint).toContain("SUB_QPERATOR_GOOGLE_CLIENT_ID");
  expect(hint).not.toContain("SUB_QPERATOR_MS_CLIENT_ID");
  act(() => root.unmount());
});

it("shows a connected address and disconnects it", async () => {
  const linked = { ...outlook, connected: true, address: "desk@acme.example", connector: "outlook" };
  const { host, fetch, button, click, onChanged, root } = await show([linked, gmail], undefined, {
    "/api/oauth/microsoft/disconnect": { body: [outlook, gmail] },
  });
  expect(host.querySelector(".signin__done")?.textContent).toContain("Outlook: desk@acme.example");
  expect(button(/Connect Outlook/)).toBeUndefined();
  await click(button(/Disconnect/));
  expect(fetch).toHaveBeenCalledWith("/api/oauth/microsoft/disconnect", { method: "POST" });
  expect(onChanged).toHaveBeenCalledOnce();
  expect(host.querySelector(".signin__done")).toBeNull();
  expect(button(/Connect Outlook/)).toBeDefined();
  act(() => root.unmount());
});

it("shows the sign-in's result from the query and Dismiss removes it", async () => {
  const { host, button, click, router, root } = await show(
    [outlook, gmail],
    "/settings/connectors?connected=desk%40acme.example&tab=x",
  );
  expect(host.querySelector("[role=status]")?.textContent).toContain("Connected desk@acme.example");
  await click(button(/Dismiss/));
  expect(host.querySelector("[role=status]")).toBeNull();
  expect(router.state.location.search).toBe("?tab=x");
  act(() => root.unmount());
});

it("shows a failed sign-in as an alert", async () => {
  const { host, root } = await show([outlook, gmail], "/settings/connectors?oauth_error=The%20user%20said%20no");
  expect(host.querySelector("[role=alert]")?.textContent).toBe("The user said no");
  expect(host.querySelector("[role=status]")).toBeNull();
  act(() => root.unmount());
});

it("shows a start that the server refuses", async () => {
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, assign });
  const { host, button, click, root } = await show([outlook, gmail], undefined, {
    "/api/oauth/microsoft/start": { status: 422, body: { message: "Outlook is not set up" } },
  });
  await click(button(/Connect Outlook/));
  expect(assign).not.toHaveBeenCalled();
  expect(host.querySelector("[role=alert]")?.textContent).toBe("Outlook is not set up");
  expect(button(/Connect Outlook/)?.disabled).toBe(false);
  act(() => root.unmount());
});
