import { GlobalWorkerOptions, TextLayer, getDocument, type PDFDocumentProxy } from "pdfjs-dist/legacy/build/pdf.mjs";
import worker from "pdfjs-dist/legacy/build/pdf.worker.min.mjs?url";
import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import type { OrderField } from "../../api/types";
import { occurrencesOf, pickOccurrences } from "../../lib/attachments";
import { scrollMotion, useDebounced } from "../../lib/hooks";
import "./pdf.css";

GlobalWorkerOptions.workerSrc = worker;

interface Props {
  href: string;
  filename: string;
  /** Shown instead when the file does not open as a PDF. */
  fallback: ReactNode;
  /** Values read from this file: each is marked where the page prints its quote. */
  marks?: OrderField[];
  /** The value to light, and bring into view. */
  lit?: string | null;
}

/** A PDF's pages stacked at the panel's width: a canvas each, under pdf.js's text layer so the text can be selected. */
export default function PdfPages({ href, filename, fallback, marks = [], lit = null }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [marked, setMarked] = useState(0);
  const width = useDebounced(useWidth(box), 100);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    const task = getDocument({ url: href });
    task.promise.then(
      (opened) => live && setDoc(opened),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
      void task.destroy();
    };
  }, [href]);
  useEffect(() => {
    const host = box.current;
    if (!host) return;
    host.querySelectorAll(".pdf__hl--lit").forEach((e) => e.classList.remove("pdf__hl--lit"));
    if (!lit) return;
    const hits = [...host.querySelectorAll<HTMLElement>(".pdf__hl")].filter((e) => e.dataset.keys?.split(" ").includes(lit));
    hits.forEach((e) => e.classList.add("pdf__hl--lit"));
    hits[0]?.scrollIntoView({ block: "center", behavior: scrollMotion() });
  }, [lit, marked]);
  if (failed) return fallback;
  return (
    <div ref={box} className="pdf" role="document" aria-label={filename}>
      {doc &&
        width > 0 &&
        Array.from({ length: doc.numPages }, (_, i) => (
          <Page key={i} doc={doc} n={i + 1} width={width} marks={marks} onMarked={() => setMarked((m) => m + 1)} />
        ))}
    </div>
  );
}

interface PageProps {
  doc: PDFDocumentProxy;
  n: number;
  width: number;
  marks: OrderField[];
  onMarked: () => void;
}

function Page({ doc, n, width, marks, onMarked }: PageProps) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const text = useRef<HTMLDivElement>(null);
  const latest = useRef({ marks, onMarked });
  latest.current = { marks, onMarked };
  useEffect(() => {
    let live = true;
    let stop = () => {};
    doc.getPage(n).then(
      (page) => {
        const [c, t] = [canvas.current, text.current];
        if (!live || !c || !t) return;
        const viewport = page.getViewport({ scale: width / page.getViewport({ scale: 1 }).width });
        const ratio = window.devicePixelRatio || 1;
        c.width = Math.floor(viewport.width * ratio);
        c.height = Math.floor(viewport.height * ratio);
        const render = page.render({ canvas: c, viewport, transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0] });
        t.replaceChildren();
        t.style.setProperty("--total-scale-factor", String(viewport.scale));
        const layer = new TextLayer({ textContentSource: page.streamTextContent(), container: t, viewport });
        render.promise.catch(() => {});
        layer.render().then(
          () => {
            if (!live) return;
            mark(t, latest.current.marks);
            latest.current.onMarked();
          },
          () => {},
        );
        stop = () => {
          render.cancel();
          layer.cancel();
        };
      },
      () => {},
    );
    return () => {
      live = false;
      stop();
    };
  }, [doc, n, width]);
  return (
    <div className="pdf__page">
      <canvas ref={canvas} />
      <div ref={text} className="pdf__text" />
    </div>
  );
}

/** Marks each value's quote on the page's text layer, in the colour of its source, on this order's line. */
function mark(layer: HTMLElement, marks: OrderField[]) {
  const spans = [...layer.querySelectorAll<HTMLElement>("span")].filter((s) => !s.querySelector("span") && s.textContent);
  const texts = spans.map((s) => s.textContent ?? "");
  const lineOf = (i: number) => Math.round(spans[i].offsetTop / 3);
  const picked = pickOccurrences(marks.map((f) => occurrencesOf(texts, f.quote)), lineOf);
  marks.forEach((f, m) => {
    for (const i of picked[m].flat()) {
      const s = spans[i];
      s.classList.add("pdf__hl");
      s.dataset.source = f.source;
      s.dataset.keys = [s.dataset.keys, f.key].filter(Boolean).join(" ");
    }
  });
}

/** The element's content width in whole pixels, followed as it changes. */
function useWidth(ref: RefObject<HTMLElement | null>): number {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [ref]);
  return width;
}
