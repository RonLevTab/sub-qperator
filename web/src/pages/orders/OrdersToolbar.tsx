import { useRef } from "react";
import type { OrderStatus } from "../../api/types";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { STATUS_LABEL } from "../../components/StatusChip";
import { isTyping, useGlobalKey } from "../../lib/hooks";

const FILTERS: (OrderStatus | "")[] = ["", "review", "queued", "running", "held", "failed", "approved", "not_order"];
const LABEL = (s: OrderStatus | "") => (!s ? "All orders" : s === "not_order" ? "Not orders" : STATUS_LABEL[s]);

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
      <label className={status ? "filter filter--on" : "filter"}>
        <Icon name="filter" />
        <span className="sr-only">Filter by status</span>
        <select value={status ?? ""} onChange={(e) => onStatus((e.target.value || undefined) as OrderStatus | undefined)}>
          {FILTERS.map((f) => (
            <option key={f || "all"} value={f}>
              {LABEL(f)} ({f ? (counts[f] ?? 0) : all})
            </option>
          ))}
        </select>
        <Icon name="chevronDown" size={14} />
      </label>
      <Button variant="primary" icon="plus" write aria-label="New order" title="New order" onClick={onNew} />
    </div>
  );
}
