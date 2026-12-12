import type { Health, OrderStatus } from "../api/types";
import { STATIC } from "../lib/env";
import "./status.css";

export const STATUS_LABEL: Record<OrderStatus, string> = {
  received: "Received",
  queued: "Queued",
  running: "Reading",
  review: "Review",
  approved: "Approved",
  failed: "Failed",
  held: "Held",
  not_order: "Not an order",
};

/** Savant has not answered yet: the mail waits for triage or a reading, or is being read. */
export const isReading = (status: OrderStatus) => status === "received" || status === "queued" || status === "running";

type Wait = "reading" | "queue" | "no-model" | "unrecorded";

/** Why an order Savant has not answered waits: being read, in the queue, no model to read it, or a demo that kept no reading. */
export function waitOf(status: OrderStatus, llm?: Health["llm"]): Wait {
  if (STATIC) return "unrecorded";
  if (status === "running") return "reading";
  return llm === "none" ? "no-model" : "queue";
}

export const WAITING: Record<Exclude<Wait, "reading">, string> = {
  queue: "Waiting for Savant",
  "no-model": "No model connected",
  unrecorded: "No recorded reading",
};

export function StatusChip({ status, reason }: { status: OrderStatus; reason?: string | null }) {
  return (
    <span className={`status status--${status}`} title={reason ?? undefined}>
      {STATUS_LABEL[status]}
    </span>
  );
}

export const StatusDot = ({ status }: { status: OrderStatus }) => (
  <span className={`sdot sdot--${status}`} aria-hidden="true" />
);
