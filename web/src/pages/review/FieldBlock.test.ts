import { describe, expect, it } from "vitest";
import type { OrderField } from "../../api/types";
import { listName, noticeOrigin, sourceLabel } from "./FieldBlock";

const NOTE = "Notice N23, 2026-11-17, Scheldt Forwarding, Operations <operations@scheldt-forwarding.example>";

/** A field as the server sends it, with only what the source line reads. */
const field = (over: Partial<OrderField>): OrderField =>
  ({ key: "k", label: "K", source: "empty", table: null, note: "", past_orders: [], ...over }) as unknown as OrderField;

describe("listName", () => {
  it("names a directory's table as a list", () => {
    expect(listName("customers")).toBe("Customer list");
    expect(listName("sites")).toBe("Site list");
    expect(listName("offices")).toBe("Office list");
    expect(listName("departments")).toBe("Department list");
  });

  it("turns a name ending in ies into y", () => {
    expect(listName("companies")).toBe("Company list");
    expect(listName("parties")).toBe("Party list");
  });

  it("reads underscores as spaces", () => {
    expect(listName("load_sites")).toBe("Load site list");
    expect(listName("invoice_parties")).toBe("Invoice party list");
  });

  it("keeps a final ss", () => {
    expect(listName("address")).toBe("Address list");
    expect(listName("glass")).toBe("Glass list");
    expect(listName("customers")).toBe("Customer list");
  });

  it("says A list when there is no table", () => {
    expect(listName(null)).toBe("A list");
    expect(listName(undefined)).toBe("A list");
    expect(listName("")).toBe("A list");
  });
});

describe("noticeOrigin", () => {
  it("reads the sender and the day off a notice's note", () => {
    expect(noticeOrigin(NOTE)).toBe("Scheldt Forwarding, 17 Nov");
  });

  it("drops a leading zero from the day and names every month", () => {
    expect(noticeOrigin("Notice N1, 2026-01-05, Acme <a@acme.example>")).toBe("Acme, 5 Jan");
    expect(noticeOrigin("Notice N7, 2026-12-31, Acme")).toBe("Acme, 31 Dec");
  });

  it("keeps a sender with no address", () => {
    expect(noticeOrigin("Notice N2, 2026-03-09, Port Desk")).toBe("Port Desk, 9 Mar");
  });

  it("reads nothing from a note that is not a notice's", () => {
    expect(noticeOrigin(null)).toBeNull();
    expect(noticeOrigin(undefined)).toBeNull();
    expect(noticeOrigin("")).toBeNull();
    expect(noticeOrigin("The desk's usual office for this customer.")).toBeNull();
    expect(noticeOrigin("Set by Notice N23, 2026-11-17, Scheldt Forwarding")).toBeNull();
    expect(noticeOrigin("Notice N23, 17-11-2026, Scheldt Forwarding")).toBeNull();
    expect(noticeOrigin("Notice N23, 2026-11-17")).toBeNull();
    expect(noticeOrigin("Notice, 2026-11-17, Scheldt Forwarding")).toBeNull();
  });

  it("gives the sender alone when the month is not one", () => {
    expect(noticeOrigin("Notice N3, 2026-13-01, Acme")).toBe("Acme");
    expect(noticeOrigin("Notice N3, 2026-00-01, Acme")).toBe("Acme");
  });

  it("gives the day alone when the sender is only an address", () => {
    expect(noticeOrigin("Notice N4, 2026-11-17, <ops@acme.example>")).toBe("17 Nov");
    expect(sourceLabel(field({ source: "notice", note: "Notice N4, 2026-11-17, <ops@acme.example>" }))).toBe(
      "Notice from an old mail · 17 Nov",
    );
  });
});

describe("sourceLabel", () => {
  it("says This mail for a value read from the mail", () => {
    expect(sourceLabel(field({ source: "mail" }))).toBe("This mail");
  });

  it("counts the approved past orders a value cites", () => {
    expect(sourceLabel(field({ source: "history", past_orders: ["a", "b", "c"] as never }))).toBe("Past orders · 3 approved");
    expect(sourceLabel(field({ source: "history", past_orders: ["a"] as never }))).toBe("Past orders · 1 approved");
    expect(sourceLabel(field({ source: "history" }))).toBe("Past orders");
  });

  it("names the list a directory value came from", () => {
    expect(sourceLabel(field({ source: "directory", table: "customers" }))).toBe("Customer list");
    expect(sourceLabel(field({ source: "directory", table: null }))).toBe("A list");
  });

  it("says where a notice came from, or only that it is one", () => {
    expect(sourceLabel(field({ source: "notice", table: "offices", note: NOTE }))).toBe(
      "Notice from an old mail · Scheldt Forwarding, 17 Nov",
    );
    expect(sourceLabel(field({ source: "notice", note: "N23" }))).toBe("Notice from an old mail");
    expect(sourceLabel(field({ source: "notice", note: null as never }))).toBe("Notice from an old mail");
  });

  it("says Empty for an empty value", () => {
    expect(sourceLabel(field({ source: "empty" }))).toBe("Empty");
  });

  it("never uses the old labels", () => {
    const labels = [
      sourceLabel(field({ source: "mail" })),
      sourceLabel(field({ source: "history", past_orders: ["a", "b"] as never })),
      sourceLabel(field({ source: "directory", table: "sites" })),
      sourceLabel(field({ source: "notice", note: NOTE })),
    ];
    for (const label of labels) expect(label).not.toMatch(/^(Mail|History|Directory|Notice ·)/);
  });
});

describe("sourceLabel with an attachment", () => {
  it("names the attachment a mail value was read from", () => {
    expect(sourceLabel(field({ source: "mail" }), "loads.pdf")).toBe("Attachment · loads.pdf");
  });

  it("says This mail when there is no attachment", () => {
    expect(sourceLabel(field({ source: "mail" }), null)).toBe("This mail");
    expect(sourceLabel(field({ source: "mail" }), undefined)).toBe("This mail");
    expect(sourceLabel(field({ source: "mail" }), "")).toBe("This mail");
  });

  it("leaves every other source's label as it is", () => {
    expect(sourceLabel(field({ source: "history", past_orders: ["a"] as never }), "loads.pdf")).toBe("Past orders · 1 approved");
    expect(sourceLabel(field({ source: "directory", table: "sites" }), "loads.pdf")).toBe("Site list");
    expect(sourceLabel(field({ source: "notice", note: NOTE }), "loads.pdf")).toBe(
      "Notice from an old mail · Scheldt Forwarding, 17 Nov",
    );
    expect(sourceLabel(field({ source: "empty" }), "loads.pdf")).toBe("Empty");
  });
});
