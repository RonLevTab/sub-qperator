import { useRef } from "react";
import type { OrderStatus } from "../../api/types";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { STATUS_LABEL } from "../../components/StatusChip";
import { isTyping, useGlobalKey } from "../../lib/hooks";

const FILTERS: (OrderStatus | undefined)[] = [undefined, "review", "queued", "running", "held", "failed", "approved", "not_order"];
const LABEL = (s: OrderStatus | undefined) => (!s ? "All" : s === "not_order" ? "Not orders" : STATUS_LABEL[s]);

interface Props {
  counts?: Partial<Record<OrderStatus, number>>;
  status?: OrderStatus;
  search: string;
  onStatus: (status?: OrderStatus) => void;
  onSearch: (text: string) => void;
  onNew: () => void;
}

export function OrdersToolbar({ counts = {}, status, search, onStatus, onSearch, onNew }: Props) {
  const searchBox = useRef<HTMLInputElement>(null);
  useGlobalKey((e) => {
    if (e.key !== "/" || isTyping(e.target)) return;
    e.preventDefault();
    searchBox.current?.focus();
  });
  const all = Object.values(counts).reduce((sum, n) => sum + (n ?? 0), 0);
  return (
    <div className="otool">
      <Button variant="primary" icon="plus" write onClick={onNew}>
        New order
      </Button>
      <div className="otool__filters" role="group" aria-label="Filter by status">
        {FILTERS.map((f) => (
          <button
            key={f ?? "all"}
            type="button"
            className={`fchip fchip--${f ?? "all"}`}
            aria-pressed={status === f}
            onClick={() => onStatus(f)}
          >
            {LABEL(f)}
            <span className="fchip__n">{f ? (counts[f] ?? 0) : all}</span>
          </button>
        ))}
      </div>
      <label className="otool__search">
        <Icon name="search" />
        <span className="sr-only">Search orders</span>
        <input
          ref={searchBox}
          type="search"
          className="input"
          placeholder="Search"
          value={search}
          onChange={(e) => onSearch(e.target.value)}
        />
        <kbd aria-hidden="true">/</kbd>
      </label>
    </div>
  );
}
