import { lazy, Suspense, useState } from "react";
import { api } from "../../api/client";
import type { MailAttachment, OrderField } from "../../api/types";
import { Empty } from "../../components/Empty";
import { Icon } from "../../components/Icon";
import { attachmentOf } from "../../lib/attachments";
import { bytes } from "../../lib/format";

const PdfPages = lazy(() => import("./PdfPages"));

const isPdf = (a: MailAttachment) => a.content_type === "application/pdf";
const isImage = (a: MailAttachment) => a.content_type.startsWith("image/");

interface Props {
  mailId: string;
  mailText: string;
  attachments: MailAttachment[];
  // The order's values, to mark where a file shows them, and the one to light.
  fields?: OrderField[];
  lit?: string | null;
}

export function Attachments({ mailId, mailText, attachments, fields = [], lit = null }: Props) {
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
              <span className="faint atts__size">{bytes(a.size)}</span>
              {a.to_model && <span className="atts__tag">Sent to Savant as a file</span>}
            </button>
            <a className="btn btn--ghost btn--sm btn--icon" href={href(a)} download={a.filename} aria-label={`Download ${a.filename}`}>
              <Icon name="download" size={14} />
            </a>
          </li>
        ))}
      </ul>
      {current && (
        <Preview
          key={current.n}
          attachment={current}
          href={href(current)}
          text={sentText(mailText, attachments, current)}
          marks={fields.filter((f) => !f.quote_span && attachmentOf(f, mailText, attachments) === current.filename)}
          lit={lit}
        />
      )}
    </div>
  );
}

/** A PDF as its pages, an image as itself, else the text Savant was sent, else the file to download. */
interface PreviewProps {
  attachment: MailAttachment;
  href: string;
  text: string | null;
  marks: OrderField[];
  lit: string | null;
}

function Preview({ attachment: a, href, text, marks, lit }: PreviewProps) {
  const file = (
    <div className="atts__file">
      <Icon name="file" size={28} />
      <p>{a.filename}</p>
      <a className="btn btn--sm" href={href} download={a.filename}>
        <Icon name="download" size={14} />
        Download
      </a>
    </div>
  );
  if (isPdf(a))
    return (
      <Suspense fallback={null}>
        <PdfPages href={href} filename={a.filename} fallback={file} marks={marks} lit={lit} />
      </Suspense>
    );
  if (isImage(a)) return <img className="atts__img" src={href} alt={a.filename} />;
  return text === null ? file : <pre className="atts__text">{text}</pre>;
}

const SECTION = /\n\n=== Attachment: (.*) ===\n/;

/** An attachment's section of the mail's text, where Savant read it; the n-th of that name for the n-th file of that name. */
function sentText(mailText: string, all: MailAttachment[], a: MailAttachment): string | null {
  const parts = mailText.split(SECTION);
  const sections = parts.flatMap((part, i) => (i % 2 === 1 && part === a.filename ? [parts[i + 1]] : []));
  return sections[all.filter((b) => b.n < a.n && b.filename === a.filename).length] ?? null;
}
