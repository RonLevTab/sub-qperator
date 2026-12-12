import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import type { OrderDetail } from "../../api/types";
import { STATUS_LABEL, StatusDot } from "../../components/StatusChip";
import { cx } from "../../lib/cx";
import "../../components/tabs.css";

/** One tab per order of a mail that books several; leaving goes through the form's unsaved-change guard. */
export function LoadStrip({ order }: { order: OrderDetail }) {
  const current = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    current.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, []);
  return (
    <div className="strip loads">
      <nav className="ctabs" aria-label="Orders in this mail">
        {order.siblings.map((s) => (
          <Link
            key={s.id}
            ref={s.id === order.id ? current : undefined}
            to={`/orders/${encodeURIComponent(s.id)}`}
            className={cx("ctab", s.id === order.id && "ctab--on")}
            aria-current={s.id === order.id ? "page" : undefined}
            title={[s.label, STATUS_LABEL[s.status]].filter(Boolean).join(" · ")}
          >
            <StatusDot status={s.status} />
            Load {s.order_index + 1}
          </Link>
        ))}
      </nav>
    </div>
  );
}
