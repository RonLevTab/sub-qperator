import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { MailAttachment } from "../../api/types";
import { Empty } from "../../components/Empty";
import { Icon } from "../../components/Icon";
import { STATIC } from "../../lib/env";
import { bytes } from "../../lib/format";

const isPdf = (a: MailAttachment) => a.content_type === "application/pdf";
const isImage = (a: MailAttachment) => a.content_type.startsWith("image/");

export function Attachments({ mailId, attachments }: { mailId: string; attachments: MailAttachment[] }) {
  const [open, setOpen] = useState(() => (attachments.find((a) => isPdf(a) || isImage(a)) ?? attachments[0])?.n);
  if (!attachments.length) return <Empty title="No attachments." />;
  const current = attachments.find((a) => a.n === open);
  const href = (a: MailAttachment) => api.attachmentHref(mailId, a);
  return (
    <div className="atts">
      <ul className="atts__list">
        {attachments.map((a) => (
          <li key={a.n} className="atts__row">
            <button type="button" className="atts__item" aria-current={a.n === open} onClick={() => setOpen(a.n)}>
              <Icon name="file" />
              <span className="atts__name">{a.filename}</span>
              <span className="faint">{bytes(a.size)}</span>
              {a.to_model && <span className="atts__tag">Sent to Savant as a file</span>}
            </button>
            <a className="btn btn--ghost btn--sm btn--icon" href={href(a)} download={a.filename} aria-label={`Download ${a.filename}`}>
              <Icon name="download" size={14} />
            </a>
          </li>
        ))}
      </ul>
      {current && isPdf(current) && <PdfFrame key={current.n} href={href(current)} filename={current.filename} />}
      {current && isImage(current) && <img className="atts__img" src={href(current)} alt={current.filename} />}
      {current && !isPdf(current) && !isImage(current) && <p className="atts__note muted">Its text is part of the mail on the Email tab.</p>}
    </div>
  );
}

/** A PDF in a frame; a static host serves an exported file with no type, so the static demo frames a typed copy. */
function PdfFrame({ href, filename }: { href: string; filename: string }) {
  const [url, setUrl] = useState(STATIC ? "" : href);
  useEffect(() => {
    if (!STATIC) return;
    let live = true;
    let made = "";
    void fetch(href)
      .then((r) => r.blob())
      .then((b) => {
        if (live) setUrl((made = URL.createObjectURL(new Blob([b], { type: "application/pdf" }))));
      });
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [href]);
  return url ? <iframe className="atts__frame" src={url} title={filename} /> : null;
}
