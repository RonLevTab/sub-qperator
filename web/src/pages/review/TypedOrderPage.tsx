import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import type { OrderField } from "../../api/types";
import { Button } from "../../components/Button";
import { Loader } from "../../components/Loader";
import { plural } from "../../lib/format";
import { useResource } from "../../lib/hooks";
import { profileOnce } from "../../lib/profile";
import { LeaveGuard } from "./dialogs";
import { OrderForm } from "./OrderForm";
import { blankFields, typedValues } from "./typed";
import { fieldErrors, useReviewForm, visibleErrors } from "./useReviewForm";
import "./review.css";

/** An order typed by hand: the filled boxes and the note become the mail Savant reads, and it fills the rest. */
export function TypedOrderPage() {
  const profile = useResource(profileOnce, []);
  const fields = useMemo(() => blankFields(profile.data?.fields ?? []), [profile.data]);
  return (
    <div className="page">
      <section className="card review__order typed" aria-labelledby="typed-title">
        <div className="rhead">
          <h1 id="typed-title" className="rhead__title">
            Type an order
          </h1>
        </div>
        {profile.error ? (
          <p className="alert review__error">{profile.error.message}</p>
        ) : profile.data ? (
          <TypedForm fields={fields} />
        ) : (
          <Loader text="Opening the form" />
        )}
      </section>
    </div>
  );
}

function TypedForm({ fields }: { fields: OrderField[] }) {
  const navigate = useNavigate();
  const form = useReviewForm(fields);
  const [today] = useState(() => new Date().toISOString());
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [attempted, setAttempted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [created, setCreated] = useState<string | null>(null);
  const filled = form.dirty || Boolean(note.trim());

  // Navigates once the guard has let go of what was typed, so leaving is not asked about.
  useEffect(() => {
    if (created) navigate(`/orders/${encodeURIComponent(created)}`, { replace: true });
  }, [created, navigate]);

  const send = async () => {
    const bad = Object.keys(form.errors).length;
    if (bad) {
      setAttempted(true);
      return setNotice(`${plural(bad, "field")} to correct first.`);
    }
    setBusy(true);
    setNotice(null);
    try {
      setCreated(String((await api.addTypedOrder(typedValues(form.values), note.trim())).order_id));
    } catch (e) {
      const issues = fieldErrors(e, fields.map((f) => f.key));
      if (Object.keys(issues).length) {
        form.setErrors(issues);
        setAttempted(true);
      }
      setNotice((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <>
      <div className="review__scroll">
        <OrderForm
          fields={fields}
          refDate={today}
          form={form}
          readOnly={false}
          shownErrors={visibleErrors(form.errors, editing, attempted)}
          entry
          onFocus={setEditing}
        >
          <div className="oform__block">
            <div className="fbox fbox--area">
              <label htmlFor="typed-note" className="fbox__label">
                Note
              </label>
              <textarea
                id="typed-note"
                className="fbox__input"
                rows={4}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </div>
          </div>
        </OrderForm>
      </div>
      <div className="abar typed__bar">
        <div className="abar__end">
          <p className="abar__note" role="status">
            {notice}
          </p>
          <Button onClick={() => navigate("/")}>Cancel</Button>
          <Button variant="primary" write disabled={!filled || busy} onClick={send}>
            Read with Savant
          </Button>
        </div>
      </div>
      <LeaveGuard when={filled && !created} />
    </>
  );
}
