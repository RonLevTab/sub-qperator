import { useRef, useState, type DragEvent } from "react";
import { api } from "../../api/client";

const MAIL_FILES = [".eml", ".txt"];

/** Sends each mail file to be read; returns the new order ids and what could not be sent. */
export async function sendMails(files: File[]): Promise<{ ids: string[]; errors: string[] }> {
  const ids: string[] = [];
  const errors: string[] = [];
  for (const file of files) {
    if (!MAIL_FILES.some((ext) => file.name.toLowerCase().endsWith(ext))) {
      errors.push(`${file.name}: only .eml and .txt files can be read.`);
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
