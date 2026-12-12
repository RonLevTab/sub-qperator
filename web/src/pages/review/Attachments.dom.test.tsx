// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import type { MailAttachment } from "../../api/types";
import { Attachments } from "./Attachments";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// pdf.js needs a real canvas; here it is enough to see that the PDF went to the page renderer.
vi.mock("./PdfPages", async () => {
  const { createElement } = await import("react");
  return { default: ({ filename }: { filename: string }) => createElement("div", { role: "document", "aria-label": filename }) };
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
