// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import type { Settings } from "../../api/types";
import { ModelSection } from "./ModelSection";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const settings: Settings = {
  effort: "low",
  history_format: "csv",
  budget_cap_usd: 5,
  reply_on_approve: false,
  poll_seconds: 30,
  triage_enabled: true,
  focus_rows: 250,
  method: "pointer",
};

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

async function show() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => {
      const body = path.startsWith("/api/settings") ? settings : { detail: "not here" };
      const status = path.startsWith("/api/settings") ? 200 : 404;
      return { ok: status < 400, status, text: async () => JSON.stringify(body) } as Response;
    }),
  );
  const host = document.createElement("div");
  document.body.append(host);
  await act(async () => {
    createRoot(host).render(<ModelSection />);
    await tick();
  });
  return host;
}

it("offers the four reading methods and a pick enables Save", async () => {
  const host = await show();
  const radios = [...host.querySelectorAll<HTMLInputElement>('input[name="Reading"]')];
  expect(radios.map((r) => r.value)).toEqual(["pointer", "keyed_pointer", "keyed", "keyed_mailbox", "keyed_rules"]);
  expect(radios.find((r) => r.checked)?.value).toBe("pointer");
  const save = [...host.querySelectorAll("button")].find((b) => b.textContent === "Save")!;
  expect(save.disabled).toBe(true);

  await act(async () => {
    radios[3].click();
    await tick();
  });
  expect(host.querySelector<HTMLInputElement>('input[name="Reading"][value="keyed_mailbox"]')!.checked).toBe(true);
  expect(save.disabled).toBe(false);
});
