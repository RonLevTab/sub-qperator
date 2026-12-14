import type { ReactNode } from "react";
import type { OrderField } from "../../api/types";
import { FieldBlock } from "./FieldBlock";
import type { MailTab } from "./MailPane";
import type { ReviewForm } from "./useReviewForm";

interface Props {
  fields: OrderField[];
  refDate: string;
  form: ReviewForm;
  readOnly: boolean;
  shownErrors: Record<string, string>;
  // Typed by hand: nothing of Savant's to compare a value with.
  entry?: boolean;
  onFocus: (key: string | null) => void;
  // The mail beside the form, when there is one.
  lit?: string | null;
  onHover?: (key: string | null) => void;
  onShow?: (tab: MailTab) => void;
  // Which attachment each value was read from, for the values read from one.
  docs?: Record<string, string>;
  children?: ReactNode;
}

const byGroup = (fields: OrderField[]) => {
  const groups = new Map<string, OrderField[]>();
  for (const f of fields) groups.set(f.group, [...(groups.get(f.group) ?? []), f]);
  return [...groups];
};

export function OrderForm(props: Props) {
  const { fields, refDate, form, readOnly, shownErrors, entry, onFocus, lit, onHover, onShow, docs, children } = props;
  return (
    <div className="oform">
      {byGroup(fields).map(([group, list]) => (
        <section key={group} className="oform__block" aria-label={group}>
          <h2 className="oform__title">{group}</h2>
          <div className="oform__grid">
            {list.map((f) => (
              <FieldBlock
                key={f.key}
                field={f}
                value={form.values[f.key] ?? null}
                error={shownErrors[f.key]}
                edited={!entry && form.edited(f)}
                lit={lit === f.key}
                readOnly={readOnly}
                refDate={refDate}
                onChange={(parsed) => form.change(f.key, parsed)}
                onReset={() => form.reset(f)}
                onFocus={() => onFocus(f.key)}
                onBlur={() => onFocus(null)}
                onHover={(inside) => onHover?.(inside ? f.key : null)}
                onShow={onShow}
                doc={docs?.[f.key]}
              />
            ))}
          </div>
        </section>
      ))}
      {children}
    </div>
  );
}
