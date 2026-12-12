import { api } from "../../api/client";
import type { ApproveResult, OrderDetail, OutputFile } from "../../api/types";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { dateTime, plural } from "../../lib/format";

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

export function ActionBar({ order, result, editable, dirty, busy, notice, onSave, onRerun, onApprove }: Props) {
  if (order.status === "approved") return <Approved order={order} result={result} />;
  return (
    <div className="abar">
      {editable && (
        <Button write disabled={!dirty || busy} onClick={onSave}>
          Save draft
        </Button>
      )}
      <Button write icon="refresh" disabled={busy} onClick={onRerun}>
        Run again
      </Button>
      <p className="abar__note" role="status">
        {notice}
      </p>
      {editable && (
        <Button variant="primary" write disabled={busy} onClick={onApprove}>
          Approve <kbd>Ctrl+Enter</kbd>
        </Button>
      )}
    </div>
  );
}

const BY_EXTENSION: Record<string, string> = { json: "JSON", csv: "CSV", xml: "XML", edi: "EDI" };
const BY_NAME: Record<string, string> = { json: "JSON", csv: "CSV", "tms-xml": "XML", iftmin: "EDI" };

const outputLabel = (f: OutputFile) => BY_EXTENSION[f.filename.split(".").pop()?.toLowerCase() ?? ""] ?? BY_NAME[f.name] ?? f.name;

function Approved({ order, result }: { order: OrderDetail; result: ApproveResult | null }) {
  const files = result?.outputs ?? order.outputs.map((name) => ({ name, filename: "" }));
  const corrections = result?.memory.corrections ?? 0;
  return (
    <div className="abar abar--done">
      <p className="abar__done">
        <Icon name="check" />
        Approved as <strong>{result?.order_no ?? order.order_no}</strong>
        {order.approved_at && <span className="faint">{dateTime(order.approved_at)}</span>}
      </p>
      {result && (
        <p className="abar__note faint">
          {result.memory.row_added ? "Added to the desk" : "Not added to the desk"}
          {corrections > 0 && `, ${plural(corrections, "correction")} kept for the next orders`}
        </p>
      )}
      <div className="abar__files">
        {files.map((f) => (
          <a key={f.name} className="btn btn--sm" href={api.outputHref(order.id, f.name)} download={f.filename || true}>
            <Icon name="download" size={14} />
            {outputLabel(f)}
          </a>
        ))}
      </div>
    </div>
  );
}
