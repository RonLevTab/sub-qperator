import type { ReactNode } from "react";
import "./loader.css";

export function Loader({ text, detail }: { text: string; detail?: ReactNode }) {
  return (
    <div className="loader" role="status">
      <span className="loader__ring" aria-hidden="true" />
      <p className="loader__text">{text}</p>
      {detail && <p className="loader__detail">{detail}</p>}
    </div>
  );
}
