import { api } from "../../api/client";
import { useResource } from "../../lib/hooks";

/** The orders either side of `id` in the queue's own order. */
export function neighbours<T>(ids: T[], id: T): { prev?: T; next?: T } {
  const at = ids.indexOf(id);
  return at < 0 ? {} : { prev: ids[at - 1], next: ids[at + 1] };
}

export function useNeighbours(id: number) {
  const list = useResource(() => api.orders({ limit: 500 }), []);
  return neighbours((list.data?.items ?? []).map((o) => o.id), id);
}
