import { useState } from "react";
import { Button } from "../../components/Button";
import { Dialog } from "../../components/Dialog";
import { plural, usd } from "../../lib/format";
import type { Warning } from "./useReviewForm";

interface RerunProps {
  open: boolean;
  busy: boolean;
  cost?: number;
  onClose: () => void;
  onRun: (note: string) => void;
}

export function RerunDialog({ open, busy, cost, onClose, onRun }: RerunProps) {
  const [note, setNote] = useState("");
  return (
    <Dialog
      open={open}
      title="Run again"
      onClose={onClose}
      actions={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" write disabled={busy} onClick={() => onRun(note.trim())}>
            Run again
          </Button>
        </>
      }
    >
      <label className="dlabel">
        What should Savant look at again?
        <textarea className="input" rows={4} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <p className="muted">
        Savant reads the mail and the whole desk again, with your note
        {cost ? `, for about ${usd(cost)} at list price.` : "."}
      </p>
    </Dialog>
  );
}

interface ApproveProps {
  warnings: Warning[];
  onClose: () => void;
  onApprove: () => void;
}

export function ApproveDialog({ warnings, onClose, onApprove }: ApproveProps) {
  return (
    <Dialog
      open={warnings.length > 0}
      title={`Approve with ${plural(warnings.length, "open flag")}?`}
      onClose={onClose}
      actions={
        <>
          <Button onClick={onClose}>Keep reviewing</Button>
          <Button variant="primary" write onClick={onApprove}>
            Approve anyway
          </Button>
        </>
      }
    >
      <ul className="flaglist">
        {warnings.map(({ field, flag }) => (
          <li key={`${field.key}-${flag.code}`}>
            <strong>{field.label}</strong> {flag.message}
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

interface LeaveProps {
  open: boolean;
  onStay: () => void;
  onLeave: () => void;
}

export function LeaveDialog({ open, onStay, onLeave }: LeaveProps) {
  return (
    <Dialog
      open={open}
      title="Leave without saving?"
      onClose={onStay}
      actions={
        <>
          <Button onClick={onStay}>Keep editing</Button>
          <Button onClick={onLeave}>Leave</Button>
        </>
      }
    >
      <p>Your changes to this order are not saved.</p>
    </Dialog>
  );
}
