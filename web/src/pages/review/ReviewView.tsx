import { useState } from "react";
import { useBeforeUnload, useBlocker } from "react-router-dom";
import { ApiError, api } from "../../api/client";
import type { ApproveResult, OrderDetail } from "../../api/types";
import { Empty } from "../../components/Empty";
import { Loader } from "../../components/Loader";
import { STATIC } from "../../lib/env";
import { clock, plural } from "../../lib/format";
import { scrollMotion, useGlobalKey, useNow } from "../../lib/hooks";
import { ActionBar } from "./ActionBar";
import { ApproveDialog, LeaveDialog, RerunDialog } from "./dialogs";
import { fieldId } from "./FieldBlock";
import { LoadStrip } from "./LoadStrip";
import { MailPane, type MailTab } from "./MailPane";
import { OrderForm } from "./OrderForm";
import { ReviewHeader } from "./ReviewHeader";
import { fieldErrors, payload, useReviewForm } from "./useReviewForm";

interface Props {
  order: OrderDetail;
  reload: () => Promise<void>;
  replace: (order: OrderDetail) => void;
}

export function ReviewView({ order, reload, replace }: Props) {
  const form = useReviewForm(order);
  const [focused, setFocused] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [tab, setTab] = useState<MailTab>("email");
  const [attempted, setAttempted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [dialog, setDialog] = useState<"rerun" | "approve" | null>(null);
  const [result, setResult] = useState<ApproveResult | null>(null);

  const reading = order.status === "queued" || order.status === "running";
  const editable = (order.status === "review" || order.status === "held") && order.fields.length > 0;
  const unsaved = editable && form.dirty;

  const blocker = useBlocker(({ currentLocation, nextLocation }) => unsaved && currentLocation.pathname !== nextLocation.pathname);
  useBeforeUnload((e) => {
    if (unsaved) e.preventDefault();
  });

  const act = async (action: () => Promise<void>) => {
    setBusy(true);
    setNotice(null);
    try {
      await action();
    } catch (e) {
      const issues = e instanceof ApiError ? fieldErrors(e.issues, order.fields.map((f) => f.key)) : {};
      if (Object.keys(issues).length) {
        form.setErrors(issues);
        setAttempted(true);
      }
      setNotice((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const focusField = (key: string) => {
    const input = document.getElementById(fieldId(key));
    input?.focus({ preventScroll: true });
    input?.scrollIntoView({ block: "center", behavior: scrollMotion() });
  };

  const save = () =>
    act(async () => {
      replace(await api.saveDraft(order.id, payload(form.values)));
      setNotice("Draft saved.");
    });

  const approve = (anyway = false) => {
    const bad = Object.keys(form.errors);
    if (bad.length) {
      setAttempted(true);
      setNotice(`${plural(bad.length, "field")} to correct first.`);
      return focusField(bad[0]);
    }
    if (!anyway && form.warnings.length) return setDialog("approve");
    setDialog(null);
    void act(async () => {
      setResult(await api.approve(order.id, payload(form.values)));
      await reload();
    });
  };

  const rerun = (note: string) =>
    act(async () => {
      await api.rerun(order.id, note);
      setDialog(null);
      setResult(null);
      await reload();
    });

  useGlobalKey((e) => {
    if (!(e.ctrlKey || e.metaKey) || document.querySelector("dialog[open]")) return;
    if (e.key === "Enter") {
      e.preventDefault();
      approve();
    } else if (e.key === "s") {
      e.preventDefault();
      if (form.dirty) void save();
    }
  }, editable && !STATIC);

  const shownErrors = Object.fromEntries(Object.entries(form.errors).filter(([key]) => attempted || key !== editing));

  return (
    <div className="review">
      <ReviewHeader order={order} />
      <div className="review__split">
        <MailPane order={order} tab={tab} lit={hovered ?? focused} focused={focused} onTab={setTab} onPick={focusField} />
        <section className="review__side" aria-label="The order">
          {order.order_count > 1 && <LoadStrip order={order} />}
          <div className="review__scroll">
            {reading ? (
              <Loader text="Savant is reading the whole desk" detail={<Elapsed since={order.started_at} />} />
            ) : order.fields.length ? (
              <OrderForm
                order={order}
                form={form}
                lit={hovered ?? focused}
                readOnly={!editable}
                shownErrors={shownErrors}
                onFocus={(key) => {
                  setEditing(key);
                  if (key) setFocused(key);
                }}
                onHover={setHovered}
                onShow={setTab}
              />
            ) : (
              <Empty title={order.status === "failed" ? "Savant could not read this mail." : "There is nothing to review yet."}>
                Run it again, with a note if something should be read differently.
              </Empty>
            )}
          </div>
          {!reading && (
            <ActionBar
              order={order}
              result={result}
              editable={editable}
              dirty={form.dirty}
              busy={busy}
              notice={notice}
              onSave={save}
              onRerun={() => setDialog("rerun")}
              onApprove={() => approve()}
            />
          )}
        </section>
      </div>
      <RerunDialog
        open={dialog === "rerun"}
        busy={busy}
        cost={order.usage?.cost_usd}
        onClose={() => setDialog(null)}
        onRun={rerun}
      />
      <ApproveDialog
        warnings={dialog === "approve" ? form.warnings : []}
        onClose={() => setDialog(null)}
        onApprove={() => approve(true)}
      />
      <LeaveDialog open={blocker.state === "blocked"} onStay={() => blocker.reset?.()} onLeave={() => blocker.proceed?.()} />
    </div>
  );
}

function Elapsed({ since }: { since?: string | null }) {
  const now = useNow(since ? 1000 : null);
  return since ? <>{clock(now - Date.parse(since))}</> : null;
}
