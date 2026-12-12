import { useParams } from "react-router-dom";
import { api } from "../../api/client";
import { Loader } from "../../components/Loader";
import { useInterval, useResource } from "../../lib/hooks";
import { NotOrder } from "./NotOrder";
import { ReviewView } from "./ReviewView";
import "./review.css";

export function ReviewPage() {
  const { id = "" } = useParams();
  const order = useResource(() => api.order(id), [id]);
  const o = order.data;
  useInterval(order.reload, o?.status === "queued" || o?.status === "running" ? 3000 : null);

  if (!o)
    return order.error ? <p className="alert review__error">{order.error.message}</p> : <Loader text="Opening the order" />;
  if (o.status === "not_order") return <NotOrder order={o} reload={order.reload} />;
  return <ReviewView key={o.id} order={o} reload={order.reload} replace={order.set} />;
}
