import { useState } from "react";
import { api } from "../../api/client";
import { Button } from "../../components/Button";
import { useDebounced, useResource } from "../../lib/hooks";

export function TableBrowser({ name, onClose }: { name: string; onClose: () => void }) {
  const [search, setSearch] = useState("");
  const q = useDebounced(search.trim(), 250);
  const table = useResource(() => api.tableRows(name, q, 50), [name, q], { keep: true });
  const rows = table.data?.rows ?? [];
  const columns = table.data?.columns.length ? table.data.columns : [...new Set(rows.flatMap((r) => Object.keys(r)))];
  return (
    <div className="card browse">
      <div className="browse__head">
        <h2>{name}</h2>
        <input
          type="search"
          className="input"
          aria-label={`Search ${name}`}
          placeholder="Search rows"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Button variant="ghost" icon="x" aria-label="Close" onClick={onClose} />
      </div>
      {table.error && <p className="alert">{table.error.message}</p>}
      <div className="browse__scroll">
        <table className="grid">
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c}>{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {columns.map((c) => (
                  <td key={c}>{r[c] ?? ""}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
