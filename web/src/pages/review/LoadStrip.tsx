import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import type { OrderDetail } from "../../api/types";
import { STATUS_LABEL, StatusDot } from "../../components/StatusChip";
import { cx } from "../../lib/cx";
import "../../components/tabs.css";

const FULL_TAB_PX = 88; // a "Load 10" tab with its dot and padding

/** True while the strip is too narrow for every tab's full label. */
function useCrowded(count: number) {
  const strip = useRef<HTMLDivElement>(null);
  const [crowded, setCrowded] = useState(false);
  useEffect(() => {
    const el = strip.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => setCrowded(entry.contentRect.width < count * FULL_TAB_PX));
    observer.observe(el);
    return () => observer.disconnect();
  }, [count]);
  return { strip, crowded };
}

/** One tab per order of a mail that books several; leaving goes through the form's unsaved-change guard. */
export function LoadStrip({ order }: { order: OrderDetail }) {
  const current = useRef<HTMLAnchorElement>(null);
  const { strip, crowded } = useCrowded(order.siblings.length);
  useEffect(() => {
    current.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, []);
  return (
    <div className="strip loads" ref={strip}>
      <nav className="ctabs" aria-label="Orders in this mail">
        {order.siblings.map((s) => (
          <Link
            key={s.id}
            ref={s.id === order.id ? current : undefined}
            to={`/orders/${encodeURIComponent(s.id)}`}
            className={cx("ctab", s.id === order.id && "ctab--on")}
            aria-current={s.id === order.id ? "page" : undefined}
            aria-label={`Load ${s.order_index + 1}`}
            title={[s.label, STATUS_LABEL[s.status]].filter(Boolean).join(" · ")}
          >
            <StatusDot status={s.status} />
            <span className="ctab__label">{crowded ? s.order_index + 1 : `Load ${s.order_index + 1}`}</span>
          </Link>
        ))}
      </nav>
    </div>
  );
}
