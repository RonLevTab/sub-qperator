import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { OrderStatus } from "../../api/types";
import { Button } from "../../components/Button";
import { Empty } from "../../components/Empty";
import { Loader } from "../../components/Loader";
import { STATIC } from "../../lib/env";
import { useDebounced, useInterval, useResource } from "../../lib/hooks";
import { NewOrderDialog } from "./NewOrderDialog";
import { OrdersTable } from "./OrdersTable";
import { OrdersToolbar } from "./OrdersToolbar";
import { sendMails, useMailDrop } from "./mailDrop";
import "./orders.css";

const PAGE = 100;

export function OrdersPage() {
  const [params, setParams] = useSearchParams();
  const status = (params.get("status") as OrderStatus | null) ?? undefined;
  const [search, setSearch] = useState(params.get("q") ?? "");
  const q = useDebounced(search.trim(), 250);
  const [limit, setLimit] = useState(PAGE);
  const [dialog, setDialog] = useState(false);
  const [fresh, setFresh] = useState<string[]>([]);
  const [problems, setProblems] = useState<string[]>([]);

  const list = useResource(() => api.orders({ status, q, limit }), [status, q, limit], { keep: true });
  const items = list.data?.items ?? [];
  useInterval(list.reload, items.some((o) => o.status === "queued" || o.status === "running") ? 3000 : null);

  const setParam = (key: string, value?: string) =>
    setParams(
      (p) => {
        if (value) p.set(key, value);
        else p.delete(key);
        return p;
      },
      { replace: key === "q" },
    );
  useEffect(() => {
    if ((params.get("q") ?? "") !== q) setParam("q", q);
  });

  const added = (ids: string[], errors: string[]) => {
    setDialog(false);
    setFresh(ids);
    setProblems(errors);
    if (ids.length) void list.reload();
  };
  const drop = useMailDrop(async (files) => {
    const sent = await sendMails(files);
    added(sent.ids, sent.errors);
  }, !STATIC && !dialog);

  const filtered = Boolean(status || q);
  return (
    <div className="orders" {...drop.handlers}>
      <OrdersToolbar
        counts={list.data?.counts}
        status={status}
        search={search}
        onSearch={setSearch}
        onStatus={(s) => setParam("status", s)}
        onNew={() => setDialog(true)}
      />
      {problems.length > 0 && (
        <div className="alert orders__alert" role="alert">
          {problems.map((p) => (
            <p key={p}>{p}</p>
          ))}
        </div>
      )}
      {list.error && <p className="alert orders__alert">{list.error.message}</p>}
      <div className="orders__body">
        {!list.data ? (
          !list.error && <Loader text="Loading orders" />
        ) : items.length ? (
          <OrdersTable items={items} fresh={fresh} />
        ) : (
          <Empty title={filtered ? "No orders match." : "No mail yet."}>
            {!filtered && "Drop a .eml or .txt file here, or use New order."}
          </Empty>
        )}
        {items.length >= limit && (
          <div className="orders__more">
            <Button onClick={() => setLimit((n) => n + PAGE)}>Show more</Button>
          </div>
        )}
      </div>
      <NewOrderDialog open={dialog} onClose={() => setDialog(false)} onAdded={added} />
      {drop.over && (
        <div className="orders__drop" aria-hidden="true">
          <p>Drop the mail to read it</p>
        </div>
      )}
    </div>
  );
}
