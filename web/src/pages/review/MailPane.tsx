import type { OrderDetail } from "../../api/types";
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

export function MailPane({ order, tab, lit, focused, onTab, onPick }: Props) {
  const tabs = [
    { id: "email" as const, label: "Email" },
    { id: "attachments" as const, label: "Attachments", count: order.mail.attachments.length },
    { id: "past" as const, label: "Past orders", count: Object.keys(order.evidence).length },
  ];
  return (
    <section className="mailpane" aria-label="The mail">
      <Tabs tabs={tabs} active={tab} label="The mail" onChange={onTab} />
      <div className="mailpane__body" role="tabpanel">
        {tab === "email" && <MailText text={order.mail.text} fields={order.fields} lit={lit} onPick={onPick} />}
        {tab === "attachments" && (
          <Attachments mailId={order.mail.id ?? order.mail_id ?? order.id} attachments={order.mail.attachments} />
        )}
        {tab === "past" && <PastOrders order={order} fieldKey={focused} />}
      </div>
    </section>
  );
}
