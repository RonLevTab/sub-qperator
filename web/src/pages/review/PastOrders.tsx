import { useEffect, useRef } from "react";
import type { OrderDetail } from "../../api/types";
import { Empty } from "../../components/Empty";
import { cx } from "../../lib/cx";
import { isoToDisplay } from "../../lib/dates";
import { humanize, plural } from "../../lib/format";

/** The past orders Savant cited; with a field focused, the ones that field followed and its column lit. */
export function PastOrders({ order, fieldKey }: { order: OrderDetail; fieldKey: string | null }) {
  const box = useRef<HTMLDivElement>(null);
  const field = order.fields.find((f) => f.key === fieldKey);
  const cited = (field?.past_orders ?? []).filter((no) => order.evidence[no]);
  const numbers = cited.length ? cited : Object.keys(order.evidence);
  const lit = cited.length ? fieldKey : null;

  useEffect(() => {
    box.current?.querySelector(".past__lit")?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [lit]);

  if (!numbers.length) return <Empty title="Savant cited no past orders for this mail." />;
  const columns = [...new Set(numbers.flatMap((no) => Object.keys(order.evidence[no])))];
  const fields = new Map(order.fields.map((f) => [f.key, f]));
  const cell = (column: string, v: unknown) =>
    v == null ? "" : fields.get(column)?.type === "date" ? isoToDisplay(String(v)) : String(v);

  return (
    <div className="past">
      <p className="past__caption">
        {field && lit
          ? `${field.label} followed ${plural(cited.length, "past order")}.${field.note ? ` ${field.note}` : ""}`
          : "Every past order Savant cited. Focus a field filled from history to see the ones it followed."}
      </p>
      <div className="past__scroll" ref={box}>
        <table className="past__table">
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c} scope="col" className={cx(c === lit && "past__lit")}>
                  {fields.get(c)?.label ?? humanize(c)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {numbers.map((no) => (
              <tr key={no}>
                {columns.map((c) => (
                  <td key={c} className={cx(c === lit && "past__lit")}>
                    {cell(c, order.evidence[no][c])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
