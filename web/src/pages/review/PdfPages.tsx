import { GlobalWorkerOptions, TextLayer, getDocument, type PDFDocumentProxy } from "pdfjs-dist/legacy/build/pdf.mjs";
import worker from "pdfjs-dist/legacy/build/pdf.worker.min.mjs?url";
import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { useDebounced } from "../../lib/hooks";
import "./pdf.css";

GlobalWorkerOptions.workerSrc = worker;

interface Props {
  href: string;
  filename: string;
  /** Shown instead when the file does not open as a PDF. */
  fallback: ReactNode;
}

/** A PDF's pages stacked at the panel's width: a canvas each, under pdf.js's text layer so the text can be selected. */
export default function PdfPages({ href, filename, fallback }: Props) {
  const box = useRef<HTMLDivElement>(null);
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
  if (failed) return fallback;
  return (
    <div ref={box} className="pdf" role="document" aria-label={filename}>
      {doc && width > 0 && Array.from({ length: doc.numPages }, (_, i) => <Page key={i} doc={doc} n={i + 1} width={width} />)}
    </div>
  );
}

function Page({ doc, n, width }: { doc: PDFDocumentProxy; n: number; width: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const text = useRef<HTMLDivElement>(null);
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
        layer.render().catch(() => {});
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
