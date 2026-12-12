import { useParams } from "react-router-dom";
import { api } from "../../api/client";
import { Loader } from "../../components/Loader";
import { isReading } from "../../components/StatusChip";
import { useInterval, useResource } from "../../lib/hooks";
import { NotOrder } from "./NotOrder";
import { ReviewView } from "./ReviewView";
import "./review.css";

export function ReviewPage() {
  const { id = "" } = useParams();
  // `keep` holds the page while moving between the orders of one mail.
  const order = useResource(() => api.order(id), [id], { keep: true });
  const o = order.data;
  useInterval(order.reload, o && isReading(o.status) ? 3000 : null);

  if (order.error && String(o?.id) !== id) return <p className="alert review__error">{order.error.message}</p>;
  if (!o) return <Loader text="Opening the order" />;
  if (o.status === "not_order") return <NotOrder order={o} reload={order.reload} />;
  return <ReviewView key={o.id} order={o} reload={order.reload} replace={order.set} />;
}
