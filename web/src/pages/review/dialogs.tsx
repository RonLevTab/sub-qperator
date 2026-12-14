import { useState } from "react";
import { useBeforeUnload, useBlocker } from "react-router-dom";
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

/** A mandatory field left empty blocks the approval (the server refuses it); any other flag only asks. */
export function ApproveDialog({ warnings, onClose, onApprove }: ApproveProps) {
  const empty = warnings.filter((w) => w.flag.code === "required_empty").length;
  return (
    <Dialog
      open={warnings.length > 0}
      title={empty ? `Fill ${plural(empty, "mandatory field")} first` : `Approve with ${plural(warnings.length, "open flag")}?`}
      onClose={onClose}
      actions={
        <>
          <Button variant={empty ? "primary" : undefined} onClick={onClose}>
            Keep reviewing
          </Button>
          {!empty && (
            <Button variant="primary" write onClick={onApprove}>
              Approve anyway
            </Button>
          )}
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

/** Asks before leaving the page while `when` holds; closing the tab gets the browser's own question. */
export function LeaveGuard({ when }: { when: boolean }) {
  const blocker = useBlocker(({ currentLocation, nextLocation }) => when && currentLocation.pathname !== nextLocation.pathname);
  useBeforeUnload((e) => {
    if (when) e.preventDefault();
  });
  const stay = () => blocker.reset?.();
  return (
    <Dialog
      open={blocker.state === "blocked"}
      title="Leave without saving?"
      onClose={stay}
      actions={
        <>
          <Button onClick={stay}>Keep editing</Button>
          <Button onClick={() => blocker.proceed?.()}>Leave</Button>
        </>
      }
    >
      <p>Your changes to this order are not saved.</p>
    </Dialog>
  );
}
