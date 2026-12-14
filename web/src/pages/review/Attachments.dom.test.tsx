// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import type { MailAttachment, OrderField } from "../../api/types";
import { Attachments } from "./Attachments";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// pdf.js needs a real canvas; here it is enough to see that the PDF went to the page renderer.
vi.mock("./PdfPages", async () => {
  const { createElement } = await import("react");
  return {
    default: ({ filename, marks = [], lit = null }: { filename: string; marks?: OrderField[]; lit?: string | null }) =>
      createElement("div", {
        role: "document",
        "aria-label": filename,
        "data-marks": marks.map((m) => m.key).join(","),
        "data-lit": lit ?? "",
      }),
  };
});

const file = (n: number, filename: string, content_type: string): MailAttachment => ({
  n,
  filename,
  content_type,
  size: 1200,
  to_model: content_type !== "text/csv",
});

const attachments = [
  file(0, "terms.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
  file(1, "loads.pdf", "application/pdf"),
  file(2, "truck.png", "image/png"),
  file(3, "pallets.csv", "text/csv"),
];
const mailText = "From: a@b.example\nSubject: Loads\n\nSee the files.\n\n=== Attachment: pallets.csv ===\nref,pallets\nA-1,33";

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

it("shows a PDF as its pages, an image as itself, else the text Savant was sent, else the file to download", async () => {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const open = async (name: string) =>
    act(async () => {
      [...host.querySelectorAll<HTMLButtonElement>(".atts__item")].find((b) => b.textContent?.includes(name))?.click();
      await tick();
      await tick();
    });
  await act(async () => {
    root.render(<Attachments mailId="m1" mailText={mailText} attachments={attachments} />);
    await tick();
    await tick();
  });

  // The first PDF or image opens first.
  expect(host.querySelector("[role=document]")?.getAttribute("aria-label")).toBe("loads.pdf");
  expect(host.querySelector("img, pre, .atts__file")).toBeNull();

  await open("truck.png");
  expect(host.querySelector("[role=document]")).toBeNull();
  expect(host.querySelector("img")?.getAttribute("src")).toBe("/api/mails/m1/attachments/2");

  await open("pallets.csv");
  expect(host.querySelector("img")).toBeNull();
  expect(host.querySelector("pre")?.textContent).toBe("ref,pallets\nA-1,33");

  await open("terms.docx");
  expect(host.querySelector("pre")).toBeNull();
  const download = host.querySelector<HTMLAnchorElement>(".atts__file a");
  expect(host.querySelector(".atts__file")?.textContent).toContain("terms.docx");
  expect(download?.getAttribute("href")).toBe("/api/mails/m1/attachments/0");
  expect(download?.getAttribute("download")).toBe("terms.docx");

  act(() => root.unmount());
  host.remove();
});

const mark = (key: string, over: Partial<OrderField>): OrderField =>
  ({ key, label: key, source: "mail", quote: "", quote_span: null, past_orders: [], note: "", ...over }) as unknown as OrderField;

const fields = [
  mark("weight", { quote: "24.000 kg" }),
  mark("pallets", { quote: "33", quote_span: [80, 82] }),
  mark("office", { source: "history", quote: "EIMGNK" }),
  mark("empty", { source: "mail", quote: "" }),
];

async function render(atts: MailAttachment[], props: { fields?: OrderField[]; lit?: string | null }) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<Attachments mailId="m1" mailText={mailText} attachments={atts} {...props} />);
    await tick();
    await tick();
  });
  return { host, root };
}

it("marks in the one PDF sent whole only the mail's values with a quote and no span, and passes the lit one", async () => {
  // loads.pdf is the only file sent to Savant whole, so a spanless quote was read from it.
  const { host, root } = await render([file(1, "loads.pdf", "application/pdf"), file(3, "pallets.csv", "text/csv")], {
    fields,
    lit: "weight",
  });
  const doc = host.querySelector("[role=document]");
  expect(doc?.getAttribute("data-marks")).toBe("weight");
  expect(doc?.getAttribute("data-lit")).toBe("weight");
  act(() => root.unmount());
  host.remove();
});

it("gives a PDF no marks when two files were sent whole, since a spanless quote could be in either", async () => {
  const two = [file(1, "loads.pdf", "application/pdf"), file(4, "plan.pdf", "application/pdf")];
  const { host, root } = await render(two, { fields, lit: "weight" });
  const doc = host.querySelector("[role=document]");
  expect(doc?.getAttribute("aria-label")).toBe("loads.pdf");
  expect(doc?.getAttribute("data-marks")).toBe("");
  expect(doc?.getAttribute("data-lit")).toBe("weight");
  act(() => root.unmount());
  host.remove();
});

it("passes no marks to a PDF when no fields are given", async () => {
  const { host, root } = await render(attachments, {});
  const doc = host.querySelector("[role=document]");
  expect(doc?.getAttribute("data-marks")).toBe("");
  expect(doc?.getAttribute("data-lit")).toBe("");
  act(() => root.unmount());
  host.remove();
});

it("shows a file that is not a PDF as before when fields are given", async () => {
  const csv = [file(3, "pallets.csv", "text/csv")];
  const { host, root } = await render(csv, { fields, lit: "weight" });
  expect(host.querySelector("[role=document]")).toBeNull();
  expect(host.querySelector("pre")?.textContent).toBe("ref,pallets\nA-1,33");
  act(() => root.unmount());
  host.remove();

  const img = [file(2, "truck.png", "image/png")];
  const shown = await render(img, { fields });
  expect(shown.host.querySelector("img")?.getAttribute("src")).toBe("/api/mails/m1/attachments/2");
  act(() => shown.root.unmount());
  shown.host.remove();
});
