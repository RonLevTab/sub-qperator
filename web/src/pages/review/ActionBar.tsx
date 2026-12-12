import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { ApproveResult, OrderDetail, OutputFile } from "../../api/types";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { dateTime, plural } from "../../lib/format";
import { useNeighbours } from "./walk";

interface Props {
  order: OrderDetail;
  result: ApproveResult | null;
  editable: boolean;
  dirty: boolean;
  busy: boolean;
  notice: string | null;
  onSave: () => void;
  onRerun: () => void;
  onApprove: () => void;
}

/** The form card's foot: the order's tools on the left, the queue in the middle, the decision on the right. */
export function ActionBar({ order, result, editable, dirty, busy, notice, onSave, onRerun, onApprove }: Props) {
  const approved = order.status === "approved";
  return (
    <div className="abar">
      <div className="abar__tools">
        {approved ? (
          <Outputs order={order} result={result} />
        ) : (
          <>
            <Button write icon="refresh" aria-label="Run again" title="Run again" disabled={busy} onClick={onRerun} />
            {editable && (
              <Button write icon="save" aria-label="Save draft" title="Save draft (Ctrl+S)" disabled={!dirty || busy} onClick={onSave} />
            )}
          </>
        )}
      </div>
      <Walk id={order.id} />
      <div className="abar__end">
        {approved ? (
          <Approved order={order} result={result} />
        ) : (
          <>
            <p className="abar__note" role="status" title={notice ?? undefined}>
              {notice}
            </p>
            {editable && (
              <Button variant="primary" write disabled={busy} onClick={onApprove}>
                Approve <kbd>Ctrl+Enter</kbd>
              </Button>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function Walk({ id }: { id: number }) {
  const { prev, next } = useNeighbours(id);
  const step = (to: number | undefined, icon: "chevronLeft" | "chevronRight", label: string) =>
    to !== undefined ? (
      <Link className="btn btn--icon" to={`/orders/${to}`} aria-label={label} title={label}>
        <Icon name={icon} />
      </Link>
    ) : (
      <Button icon={icon} aria-label={label} disabled />
    );
  return (
    <nav className="abar__walk" aria-label="The queue">
      {step(prev, "chevronLeft", "Previous order")}
      {step(next, "chevronRight", "Next order")}
    </nav>
  );
}

const BY_EXTENSION: Record<string, string> = { json: "JSON", csv: "CSV", xml: "XML", edi: "EDI" };
const BY_NAME: Record<string, string> = { json: "JSON", csv: "CSV", "tms-xml": "XML", iftmin: "EDI" };

const outputLabel = (f: OutputFile) => BY_EXTENSION[f.filename.split(".").pop()?.toLowerCase() ?? ""] ?? BY_NAME[f.name] ?? f.name;

function Outputs({ order, result }: { order: OrderDetail; result: ApproveResult | null }) {
  const files = result?.outputs ?? order.outputs.map((name) => ({ name, filename: "" }));
  return (
    <>
      {files.map((f) => (
        <a
          key={f.name}
          className="btn"
          href={api.outputHref(order.id, f.name)}
          download={f.filename || true}
          title={`Download the ${outputLabel(f)} file`}
        >
          <Icon name="download" size={14} />
          {outputLabel(f)}
        </a>
      ))}
    </>
  );
}

function Approved({ order, result }: { order: OrderDetail; result: ApproveResult | null }) {
  const corrections = result?.memory.corrections ?? 0;
  return (
    <div className="abar__done">
      <p>
        <Icon name="check" />
        Approved as <strong>{result?.order_no ?? order.order_no}</strong>
      </p>
      <p className="faint">
        {order.approved_at && dateTime(order.approved_at)}
        {result && ` · ${result.memory.row_added ? "Added to the desk" : "Not added to the desk"}`}
        {corrections > 0 && `, ${plural(corrections, "correction")} kept for the next orders`}
      </p>
    </div>
  );
}
