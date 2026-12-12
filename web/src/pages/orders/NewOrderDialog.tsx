import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import { Button } from "../../components/Button";
import { Dialog } from "../../components/Dialog";
import { Icon } from "../../components/Icon";
import { cx } from "../../lib/cx";
import { STATIC } from "../../lib/env";
import { MAIL_FILES, sendMails, useMailDrop } from "./mailDrop";

interface Props {
  open: boolean;
  onClose: () => void;
  onAdded: (ids: number[], errors: string[]) => void;
}

/** Three ways in: a mail or document file, a pasted mail, or an order typed field by field. */
export function NewOrderDialog({ open, onClose, onAdded }: Props) {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const picker = useRef<HTMLInputElement>(null);

  const sendFiles = async (files: File[]) => {
    setBusy(true);
    const sent = await sendMails(files);
    setBusy(false);
    if (sent.ids.length) onAdded(sent.ids, sent.errors);
    else setErrors(sent.errors);
  };
  const sendText = async () => {
    setBusy(true);
    try {
      const created = await api.pasteMail(text);
      setText("");
      onAdded([created.order_id], []);
    } catch (e) {
      setErrors([(e as Error).message]);
    } finally {
      setBusy(false);
    }
  };
  const close = () => {
    setErrors([]);
    onClose();
  };
  const drop = useMailDrop(sendFiles, !STATIC && !busy);

  return (
    <Dialog
      open={open}
      title="New order"
      onClose={close}
      actions={
        <>
          <Button className="dialog__aside" write onClick={() => navigate("/orders/new")}>
            Type an order
          </Button>
          <Button onClick={close}>Cancel</Button>
          <Button variant="primary" write disabled={!text.trim() || busy} onClick={sendText}>
            Read the mail
          </Button>
        </>
      }
    >
      <div className={cx("dropzone", drop.over && "dropzone--over")} {...drop.handlers}>
        <Icon name="upload" size={20} />
        <p>Drop a mail or a document here</p>
        <Button size="sm" write disabled={busy} onClick={() => picker.current?.click()}>
          Pick a file
        </Button>
        <input
          ref={picker}
          type="file"
          accept={MAIL_FILES.join(",")}
          multiple
          hidden
          onChange={(e) => void sendFiles([...(e.target.files ?? [])])}
        />
      </div>
      <label className="paste">
        <span className="muted">Or paste the mail, with its From and Subject lines if you have them</span>
        <textarea className="input paste__text" rows={9} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      {errors.map((e) => (
        <p key={e} className="alert" role="alert">
          {e}
        </p>
      ))}
    </Dialog>
  );
}
