import { useRef, useState, type DragEvent } from "react";
import { api } from "../../api/client";

// Mails, and documents that arrive on their own.
export const MAIL_FILES = [".eml", ".txt", ".pdf", ".doc", ".docx", ".xlsx", ".csv", ".tsv", ".json", ".xml", ".md", ".png", ".jpg", ".jpeg", ".webp"];

export const readable = (name: string) => MAIL_FILES.some((ext) => name.toLowerCase().endsWith(ext));

/** Sends each mail or document to be read; returns the new order ids and what could not be sent. */
export async function sendMails(files: File[]): Promise<{ ids: number[]; errors: string[] }> {
  const ids: number[] = [];
  const errors: string[] = [];
  for (const file of files) {
    if (!readable(file.name)) {
      errors.push(`${file.name}: only mails (.eml, .txt) and documents (PDF, Word, Excel, images, CSV) can be read.`);
      continue;
    }
    try {
      ids.push((await api.uploadMail(file)).order_id);
    } catch (e) {
      errors.push(`${file.name}: ${(e as Error).message}`);
    }
  }
  return { ids, errors };
}

/** Drag-and-drop of files onto an element; `over` is true while files hover it. */
export function useMailDrop(onFiles: (files: File[]) => void, enabled: boolean) {
  const [over, setOver] = useState(false);
  const depth = useRef(0);
  const accepts = (e: DragEvent) => enabled && e.dataTransfer.types.includes("Files");
  const handlers = {
    onDragEnter: (e: DragEvent) => {
      if (!accepts(e)) return;
      e.stopPropagation();
      depth.current += 1;
      setOver(true);
    },
    onDragOver: (e: DragEvent) => {
      if (!accepts(e)) return;
      e.stopPropagation();
      e.preventDefault();
    },
    onDragLeave: (e: DragEvent) => {
      if (!accepts(e)) return;
      e.stopPropagation();
      depth.current = Math.max(0, depth.current - 1);
      if (!depth.current) setOver(false);
    },
    onDrop: (e: DragEvent) => {
      if (!accepts(e)) return;
      e.stopPropagation();
      e.preventDefault();
      depth.current = 0;
      setOver(false);
      onFiles([...e.dataTransfer.files]);
    },
  };
  return { over, handlers };
}
