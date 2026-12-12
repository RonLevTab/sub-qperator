import type { OrderStatus } from "../api/types";
import "./status.css";

export const STATUS_LABEL: Record<OrderStatus, string> = {
  queued: "Queued",
  running: "Reading",
  review: "Review",
  approved: "Approved",
  failed: "Failed",
  held: "Held",
  not_order: "Not an order",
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
