import { useRef, useState } from "react";
import { api } from "../../api/client";
import type { TableInfo } from "../../api/types";
import { useHealth } from "../../app/health";
import { Button } from "../../components/Button";
import { compact, formatInt } from "../../lib/format";
import { useResource } from "../../lib/hooks";
import { PromptBar } from "./PromptBar";
import { Section, SectionLoading } from "./Section";
import { TableBrowser } from "./TableBrowser";

const columnCount = (t: TableInfo) => (Array.isArray(t.columns) ? t.columns.length : t.columns);

export function DataSection() {
  const tables = useResource(api.tables, []);
  const health = useHealth();
  const [browsing, setBrowsing] = useState<string | null>(null);
  const [target, setTarget] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  if (!tables.data) return <SectionLoading error={tables.error} />;

  const pick = (name: string) => {
    setTarget(name);
    picker.current?.click();
  };
  const sync = async (name: string) => {
    setStatus(`Copying ${name} from the database`);
    try {
      const result = await api.syncTable(name);
      setStatus(`${name} now holds ${formatInt(result.table.rows)} rows from the database.${result.problems.length ? ` ${result.problems[0]}` : ""}`);
      await tables.reload();
    } catch (e) {
      setStatus(`${name} was not copied: ${(e as Error).message}`);
    }
  };
  const upload = async (file?: File) => {
    if (!file || !target) return;
    setStatus(`Uploading ${file.name} to ${target}`);
    try {
      await api.uploadTable(target, file);
      setStatus(`${target} now holds ${file.name}.`);
      await tables.reload();
    } catch (e) {
      setStatus(`${file.name} was not loaded: ${(e as Error).message}`);
    }
  };

  return (
    <Section title="Data">
      <PromptBar blocks={health?.desk.blocks} tables={tables.data} />
      <div className="card sect__scroll">
        <table className="grid dtable">
          <thead>
            <tr>
              <th>Table</th>
              <th>Role</th>
              <th>File</th>
              <th className="num">Rows</th>
              <th className="num">Columns</th>
              <th className="num">Tokens</th>
              <th aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {tables.data.map((t) => (
              <tr key={t.name}>
                <td className="dtable__name">{t.name}</td>
                <td>{t.role === "history" ? "History" : "Directory"}</td>
                <td>
                  <code>{t.file}</code>
                </td>
                <td className="num">{formatInt(t.rows)}</td>
                <td className="num">{columnCount(t)}</td>
                <td className="num">{compact(t.est_tokens)}</td>
                <td className="dtable__actions">
                  <Button size="sm" variant="ghost" onClick={() => setBrowsing(browsing === t.name ? null : t.name)}>
                    {browsing === t.name ? "Hide rows" : "Rows"}
                  </Button>
                  {t.synced_from && (
                    <Button size="sm" write title={`From the database in ${t.synced_from}`} onClick={() => sync(t.name)}>
                      Sync now
                    </Button>
                  )}
                  <Button size="sm" icon="upload" write onClick={() => pick(t.name)}>
                    Upload
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {status && (
        <p className="sect__state" role="status">
          {status}
        </p>
      )}
      <input
        ref={picker}
        type="file"
        accept=".csv,.jsonl"
        hidden
        onChange={(e) => {
          void upload(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      {browsing && <TableBrowser key={browsing} name={browsing} onClose={() => setBrowsing(null)} />}
    </Section>
  );
}
