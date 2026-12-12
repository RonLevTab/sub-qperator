import type { OrderDetail, OrderField } from "../../api/types";
import { FieldBlock } from "./FieldBlock";
import type { MailTab } from "./MailPane";
import type { ReviewForm } from "./useReviewForm";

interface Props {
  order: OrderDetail;
  form: ReviewForm;
  lit: string | null;
  readOnly: boolean;
  shownErrors: Record<string, string>;
  onFocus: (key: string | null) => void;
  onHover: (key: string | null) => void;
  onShow: (tab: MailTab) => void;
}

const byGroup = (fields: OrderField[]) => {
  const groups = new Map<string, OrderField[]>();
  for (const f of fields) groups.set(f.group, [...(groups.get(f.group) ?? []), f]);
  return [...groups];
};

export function OrderForm({ order, form, lit, readOnly, shownErrors, onFocus, onHover, onShow }: Props) {
  return (
    <div className="oform">
      {byGroup(order.fields).map(([group, fields]) => (
        <section key={group} className="oform__block" aria-label={group}>
          <h2 className="oform__title">{group}</h2>
          <div className="oform__grid">
            {fields.map((f) => (
              <FieldBlock
                key={f.key}
                field={f}
                value={form.values[f.key] ?? null}
                error={shownErrors[f.key]}
                edited={form.edited(f)}
                lit={lit === f.key}
                readOnly={readOnly}
                refDate={order.mail.received_at}
                onChange={(parsed) => form.change(f.key, parsed)}
                onReset={() => form.reset(f)}
                onFocus={() => onFocus(f.key)}
                onBlur={() => onFocus(null)}
                onHover={(inside) => onHover(inside ? f.key : null)}
                onShow={onShow}
              />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
