import { afterEach, expect, it, vi } from "vitest";
import { readable, sendMails } from "./mailDrop";

afterEach(() => vi.unstubAllGlobals());

it("reads mails and documents, and nothing else", () => {
  for (const name of ["order.eml", "Paste.TXT", "scan.pdf", "plan.xlsx", "letter.docx", "photo.JPEG", "load.webp", "sheet.csv", "data.tsv"])
    expect(readable(name)).toBe(true);
  for (const name of ["archive.zip", "old.xls", "order.pdf.exe", "README"]) expect(readable(name)).toBe(false);
});

it("sends what it can read and names what it cannot", async () => {
  const fetch = vi.fn(async (_url: string, _init?: RequestInit) => {
    return { ok: true, status: 200, text: async () => JSON.stringify({ mail_id: "m1", order_id: 7 }) } as Response;
  });
  vi.stubGlobal("fetch", fetch);
  const sent = await sendMails([new File(["%PDF"], "scan.pdf"), new File(["PK"], "archive.zip")]);
  expect(sent.ids).toEqual([7]);
  expect(sent.errors).toEqual(["archive.zip: only mails (.eml, .txt) and documents (PDF, Word, Excel, images, CSV) can be read."]);
  expect(fetch).toHaveBeenCalledTimes(1);
});
