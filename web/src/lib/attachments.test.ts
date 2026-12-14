import { describe, expect, it } from "vitest";
import type { MailAttachment, OrderField } from "../api/types";
import { attachmentOf, attachmentsOf, occurrencesOf, pickOccurrences } from "./attachments";

/** A field as the server sends it, with only what the attachment rule reads. */
const field = (over: Partial<OrderField>): OrderField =>
  ({ key: "k", label: "K", source: "mail", quote: "", quote_span: null, past_orders: [], note: "", ...over }) as unknown as OrderField;

const file = (n: number, filename: string, to_model: boolean): MailAttachment => ({
  n,
  filename,
  content_type: to_model ? "application/pdf" : "text/csv",
  size: 1200,
  to_model,
});

const body = "From: a@b.example\nSubject: Loads\n\nRef PO-77, see the files.";
const csvHead = "\n\n=== Attachment: pallets.csv ===\n";
const xlsHead = "\n\n=== Attachment: plan.xlsx ===\n";
const mailText = `${body}${csvHead}ref,pallets\nA-1,33${xlsHead}load,weight\n1,24000`;
const spanOf = (quote: string): [number, number] => {
  const at = mailText.indexOf(quote);
  return [at, at + quote.length];
};

describe("attachmentOf", () => {
  it("is null for a value not read from the mail, or with no quote", () => {
    const one = [file(0, "order.pdf", true)];
    expect(attachmentOf(field({ source: "history", quote: "33" }), mailText, one)).toBeNull();
    expect(attachmentOf(field({ source: "directory", quote: "33" }), mailText, one)).toBeNull();
    expect(attachmentOf(field({ source: "mail", quote: "" }), mailText, one)).toBeNull();
  });

  it("is null for a quote in the body, before any heading", () => {
    expect(attachmentOf(field({ quote: "PO-77", quote_span: spanOf("PO-77") }), mailText, [])).toBeNull();
  });

  it("names the attachment whose heading starts before the span", () => {
    expect(attachmentOf(field({ quote: "A-1,33", quote_span: spanOf("A-1,33") }), mailText, [])).toBe("pallets.csv");
  });

  it("names the last of two headings before the span", () => {
    expect(attachmentOf(field({ quote: "24000", quote_span: spanOf("24000") }), mailText, [])).toBe("plan.xlsx");
  });

  it("reads the span, not the attachments sent whole, when there is one", () => {
    const one = [file(0, "order.pdf", true)];
    expect(attachmentOf(field({ quote: "PO-77", quote_span: spanOf("PO-77") }), mailText, one)).toBeNull();
  });

  it("without a span, names the one file sent to Savant whole", () => {
    const atts = [file(0, "order.pdf", true), file(1, "pallets.csv", false)];
    expect(attachmentOf(field({ quote: "24.000 kg" }), mailText, atts)).toBe("order.pdf");
  });

  it("without a span, is null when no file or two files were sent whole", () => {
    expect(attachmentOf(field({ quote: "24.000 kg" }), mailText, [])).toBeNull();
    expect(attachmentOf(field({ quote: "24.000 kg" }), mailText, [file(1, "pallets.csv", false)])).toBeNull();
    const two = [file(0, "order.pdf", true), file(1, "scan.png", true)];
    expect(attachmentOf(field({ quote: "24.000 kg" }), mailText, two)).toBeNull();
  });
});

describe("attachmentsOf", () => {
  it("holds only the fields read from an attachment", () => {
    const fields = [
      field({ key: "ref", quote: "PO-77", quote_span: spanOf("PO-77") }),
      field({ key: "pallets", quote: "A-1,33", quote_span: spanOf("A-1,33") }),
      field({ key: "weight", quote: "24000", quote_span: spanOf("24000") }),
      field({ key: "office", source: "history", quote: "x" }),
      field({ key: "empty", source: "empty" }),
    ];
    expect(attachmentsOf(fields, mailText, [])).toEqual({ pallets: "pallets.csv", weight: "plan.xlsx" });
  });

  it("is empty when nothing was read from one", () => {
    expect(attachmentsOf([field({ key: "ref", quote: "PO-77", quote_span: spanOf("PO-77") })], mailText, [])).toEqual({});
  });
});

describe("occurrencesOf", () => {
  it("finds a quote inside one piece", () => {
    expect(occurrencesOf(["Load", "PO-77 Antwerp", "Unload"], "PO-77")).toEqual([[1]]);
  });

  it("finds a quote across several pieces", () => {
    expect(occurrencesOf(["Ref", "PO-", "77", "end"], "PO-77")).toEqual([[1, 2]]);
  });

  it("ignores spacing and case", () => {
    expect(occurrencesOf(["24.000", " KG"], "24.000 kg")).toEqual([[0, 1]]);
    expect(occurrencesOf(["ANT  WERP"], "antwerp")).toEqual([[0]]);
  });

  it("gives every occurrence its own list", () => {
    expect(occurrencesOf(["1", "24000", "2", "24000"], "24000")).toEqual([[1], [3]]);
  });

  it("is empty for an empty or blank quote and for no match", () => {
    expect(occurrencesOf(["a", "b"], "")).toEqual([]);
    expect(occurrencesOf(["a", "b"], "   \n")).toEqual([]);
    expect(occurrencesOf(["a", "b"], "PO-77")).toEqual([]);
    expect(occurrencesOf([], "PO-77")).toEqual([]);
  });
});

describe("pickOccurrences", () => {
  // Pieces 0 to 9, two pieces a line: line = floor(piece / 2).
  const lineOf = (piece: number) => Math.floor(piece / 2);

  it("keeps a value found once at its one occurrence", () => {
    expect(pickOccurrences([[[4]]], lineOf)).toEqual([[[4]]]);
  });

  it("keeps only the occurrence on a line that holds a value found once", () => {
    // The reference is on line 2 alone; the weight is printed on lines 1 and 2.
    const found = [[[4]], [[3], [5]]];
    expect(pickOccurrences(found, lineOf)).toEqual([[[4]], [[5]]]);
  });

  it("keeps every occurrence when none is on such a line", () => {
    const found = [[[8]], [[3], [5]]];
    expect(pickOccurrences(found, lineOf)).toEqual([[[8]], [[3], [5]]]);
  });

  it("keeps every occurrence when no value is found once", () => {
    const found = [[[3], [5]], [[2], [6]]];
    expect(pickOccurrences(found, lineOf)).toEqual(found);
  });

  it("anchors on any piece of a once-found value that spans lines", () => {
    const found = [[[1, 2]], [[0], [6]], [[3], [8]]];
    expect(pickOccurrences(found, lineOf)).toEqual([[[1, 2]], [[0]], [[3]]]);
  });
});
