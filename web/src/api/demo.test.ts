import { describe, expect, it } from "vitest";
import { staticUrl } from "./static";
import type { OrderDetail, OrderList } from "./types";

// Vite reads glob options only as literals.
const [index] = Object.values(
  import.meta.glob<Record<string, string>>("../../public/demo/index.json", { eager: true, import: "default" }),
);
const [list] = Object.values(import.meta.glob<OrderList>("../../public/demo/api/orders.json", { eager: true, import: "default" }));
const details = Object.values(
  import.meta.glob<OrderDetail>("../../public/demo/api/orders/*.json", { eager: true, import: "default" }),
);
const byId = new Map(details.map((o) => [o.id, o]));

describe("the static demo", () => {
  it("is read where the export's index puts each page and file", () => {
    for (const [path, file] of Object.entries(index)) expect(staticUrl(path)).toBe(`/demo/${file}`);
  });

  it("lists every recorded order once, with its place in the mail and the counts", () => {
    expect(list.items.map((i) => i.id).sort()).toEqual([...byId.keys()].sort());
    expect(list.total).toBe(list.items.length);
    for (const i of list.items) {
      const o = byId.get(i.id)!;
      expect([i.order_index, i.order_count, i.label]).toEqual([o.order_index, o.order_count, o.label]);
    }
    for (const [status, n] of Object.entries(list.counts)) {
      expect(list.items.filter((i) => i.status === status)).toHaveLength(n);
    }
  });

  it("gives each order every order of its mail, by index, itself among them", () => {
    for (const o of details) {
      expect(o.siblings.map((s) => s.order_index)).toEqual([...Array(o.order_count).keys()]);
      expect(o.siblings[o.order_index].id).toBe(o.id);
      for (const s of o.siblings) {
        const sibling = byId.get(s.id)!;
        expect([s.status, s.label, sibling.mail.id]).toEqual([sibling.status, sibling.label, o.mail.id]);
      }
    }
  });

  it("holds a mail that books several orders", () => {
    expect(details.some((o) => o.order_count > 1)).toBe(true);
  });
});
