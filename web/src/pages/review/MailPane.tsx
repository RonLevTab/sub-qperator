import { Link } from "react-router-dom";
import type { OrderDetail } from "../../api/types";
import { Icon } from "../../components/Icon";
import { Tabs } from "../../components/Tabs";
import { Attachments } from "./Attachments";
import { MailText } from "./MailText";
import { PastOrders } from "./PastOrders";

export type MailTab = "email" | "attachments" | "past";

interface Props {
  order: OrderDetail;
  tab: MailTab;
  lit: string | null;
  focused: string | null;
  onTab: (tab: MailTab) => void;
  onPick: (key: string) => void;
}

/** The left card: back to the queue, and the mail as Savant read it. */
export function MailPane({ order, tab, lit, focused, onTab, onPick }: Props) {
  const tabs = [
    { id: "email" as const, label: "Email", icon: "mail" as const },
    { id: "attachments" as const, label: "Attachments", icon: "clip" as const, count: order.mail.attachments.length },
    { id: "past" as const, label: "Past orders", icon: "clock" as const, count: Object.keys(order.evidence).length },
  ];
  return (
    <section className="card mailpane" aria-label="The mail">
      <div className="strip">
        <Link to="/" className="btn btn--sm btn--icon mailpane__back" aria-label="Back to orders" title="Back to orders">
          <Icon name="chevronLeft" />
        </Link>
        <Tabs tabs={tabs} active={tab} label="The mail" onChange={onTab} />
      </div>
      <div className="mailpane__body" role="tabpanel">
        {tab === "email" && <MailText text={order.mail.text} fields={order.fields} lit={lit} onPick={onPick} />}
        {tab === "attachments" && (
          <Attachments
            mailId={order.mail.id}
            mailText={order.mail.text}
            attachments={order.mail.attachments}
            fields={order.fields}
            lit={lit}
          />
        )}
        {tab === "past" && <PastOrders order={order} fieldKey={focused} />}
      </div>
    </section>
  );
}
