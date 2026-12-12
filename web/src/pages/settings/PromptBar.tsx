import type { PromptBlock, TableInfo } from "../../api/types";
import { compact, formatInt, share } from "../../lib/format";
import { WINDOW_TOKENS } from "../../lib/savant";
import { composition } from "./composition";

interface Props {
  blocks?: Partial<Record<PromptBlock, number>>;
  tables: TableInfo[];
}

/** One mail's prompt against Savant's window, part by part. */
export function PromptBar({ blocks, tables }: Props) {
  const parts = composition(blocks, tables);
  const total = parts.reduce((n, p) => n + p.tokens, 0);
  const width = (tokens: number) => `${(tokens / Math.max(WINDOW_TOKENS, total)) * 100}%`;
  return (
    <div className="card pbar">
      <div className="pbar__head">
        <h2>What Savant reads for each mail</h2>
        <p className="num muted">
          <strong>{formatInt(total)}</strong> of {formatInt(WINDOW_TOKENS)} tokens ({share(total / WINDOW_TOKENS)})
        </p>
      </div>
      <div className="pbar__track" role="img" aria-label={`${compact(total)} of ${compact(WINDOW_TOKENS)} tokens`}>
        {parts.map(
          (p) =>
            p.tokens > 0 && (
              <span key={p.id} className="pbar__seg" data-part={p.id} style={{ width: width(p.tokens) }} title={`${p.label}: ${formatInt(p.tokens)}`} />
            ),
        )}
      </div>
      <ul className="pbar__legend">
        {parts.map((p) => (
          <li key={p.id}>
            <span className="pbar__key" data-part={p.id} aria-hidden="true" />
            {p.label}
            <span className="num faint">{p.tokens || blocks ? compact(p.tokens) : "not reported"}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
