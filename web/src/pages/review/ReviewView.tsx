import { useMemo, useState } from "react";
import { api } from "../../api/client";
import type { ApproveResult, OrderDetail } from "../../api/types";
import { useHealth } from "../../app/health";
import { Empty } from "../../components/Empty";
import { Loader } from "../../components/Loader";
import { WAITING, isReading, waitOf } from "../../components/StatusChip";
import { attachmentsOf } from "../../lib/attachments";
import { STATIC } from "../../lib/env";
import { clock, plural } from "../../lib/format";
import { scrollMotion, useGlobalKey, useNow } from "../../lib/hooks";
import { ActionBar } from "./ActionBar";
import { ApproveDialog, LeaveGuard, RerunDialog } from "./dialogs";
import { fieldId } from "./FieldBlock";
import { LoadStrip } from "./LoadStrip";
import { MailPane, type MailTab } from "./MailPane";
import { OrderForm } from "./OrderForm";
import { ReviewHeader } from "./ReviewHeader";
import { fieldErrors, payload, useReviewForm, visibleErrors } from "./useReviewForm";

interface Props {
  order: OrderDetail;
  reload: () => Promise<void>;
  replace: (order: OrderDetail) => void;
}

export function ReviewView({ order, reload, replace }: Props) {
  const form = useReviewForm(order.fields);
  const [focused, setFocused] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [tab, setTab] = useState<MailTab>("email");
  const [attempted, setAttempted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [dialog, setDialog] = useState<"rerun" | "approve" | null>(null);
  const [result, setResult] = useState<ApproveResult | null>(null);

  const docs = useMemo(() => attachmentsOf(order.fields, order.mail.text, order.mail.attachments), [order]);
  const reading = isReading(order.status);
  const editable = (order.status === "review" || order.status === "held") && order.fields.length > 0;
  const unsaved = editable && form.dirty;

  const act = async (action: () => Promise<void>) => {
    setBusy(true);
    setNotice(null);
    try {
      await action();
    } catch (e) {
      const issues = fieldErrors(e, order.fields.map((f) => f.key));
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
      replace({ ...order, fields: (await api.saveDraft(order.id, payload(form.values))).fields });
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

  const shownErrors = visibleErrors(form.errors, editing, attempted);

  return (
    <div className="page review">
      <MailPane order={order} tab={tab} lit={hovered ?? focused} focused={focused} onTab={setTab} onPick={focusField} />
      <section className="card review__order" aria-label="The order">
        {order.order_count > 1 && <LoadStrip order={order} />}
        <ReviewHeader order={order} />
        <div className="review__scroll">
          {reading ? (
            <Waiting order={order} />
          ) : order.fields.length ? (
            <OrderForm
              fields={order.fields}
              refDate={order.mail.received_at}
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
              docs={docs}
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
      <LeaveGuard when={unsaved} />
    </div>
  );
}

/** In place of the form until Savant answers: what the order waits for, as it is. */
function Waiting({ order }: { order: OrderDetail }) {
  const wait = waitOf(order.status, useHealth()?.llm);
  if (wait === "reading") return <Loader text="Savant is reading the whole desk" detail={<Elapsed since={order.started_at} />} />;
  return (
    <Empty title={WAITING[wait]}>
      {wait === "no-model" && (
        <>
          Add <code>SUBQ_API_KEY</code> to <code>.env</code> and restart the app.
        </>
      )}
    </Empty>
  );
}

function Elapsed({ since }: { since?: string | null }) {
  const now = useNow(since ? 1000 : null);
  return since ? <>{clock(now - Date.parse(since))}</> : null;
}
