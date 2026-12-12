import { useState } from "react";
import { api } from "../../api/client";
import type { OrderDetail } from "../../api/types";
import { Button } from "../../components/Button";
import { seconds } from "../../lib/format";
import { MailText } from "./MailText";
import { ReviewHeader } from "./ReviewHeader";

/** A mail the triage found no order in: the mail, why, and one way to read it anyway. */
export function NotOrder({ order, reload }: { order: OrderDetail; reload: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const triage = order.triage;
  const readAnyway = async () => {
    setBusy(true);
    try {
      await api.readAnyway(order.id);
      await reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="review">
      <ReviewHeader order={order} />
      <div className="notorder">
        <div className="notorder__bar">
          <p className="notorder__reason" title={triage ? `${triage.model}, ${seconds(triage.latency_ms / 1000)}` : undefined}>
            {triage?.reason ?? order.status_reason ?? "No order found in this mail."}
          </p>
          <Button variant="primary" write disabled={busy} onClick={readAnyway}>
            Read it as an order
          </Button>
        </div>
        {error && <p className="alert">{error}</p>}
        <div className="card notorder__mail">
          <MailText text={order.mail.text} fields={[]} lit={null} onPick={() => undefined} />
        </div>
      </div>
    </div>
  );
}
