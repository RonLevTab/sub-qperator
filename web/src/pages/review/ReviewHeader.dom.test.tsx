// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it } from "vitest";
import type { OrderDetail } from "../../api/types";
import { ReviewHeader } from "./ReviewHeader";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const MESSAGE =
  "A notice changed this since it was read: equipment_type is 13.6 MEGA from 2026-12-01 (Site <a@genk.example>). Run again to apply it.";

const order = (over: Partial<OrderDetail> = {}) =>
  ({
    id: 1,
    status: "review",
    status_reason: null,
    order_count: 1,
    summary: "Steel coils from Genk to Milan.",
    mail: { subject: "Transport order" },
    usage: null,
    rerun_note: null,
    triage: null,
    rule_alert: null,
    ...over,
  }) as unknown as OrderDetail;

afterEach(() => {
  document.body.innerHTML = "";
});

function render(detail: OrderDetail) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() => root.render(<ReviewHeader order={detail} />));
  return { host, root };
}

it("shows the rule alert when a new rule would change the order", () => {
  const alert = { rulebook_id: 3, rule_id: "R1", field: "equipment_type", value: "13.6 MEGA", message: MESSAGE };
  const { host, root } = render(order({ rule_alert: alert }));
  const shown = host.querySelector(".rhead__alert");
  expect(shown?.textContent).toBe(MESSAGE);
  expect(shown?.getAttribute("role")).toBe("status");
  act(() => root.unmount());
});

it("shows no alert when there is none", () => {
  const { host, root } = render(order());
  expect(host.querySelector(".rhead__alert")).toBeNull();
  expect(host.querySelector(".rhead__title")?.textContent).toBe("Steel coils from Genk to Milan.");
  act(() => root.unmount());
});
