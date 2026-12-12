import { api } from "../../api/client";
import type { ResultTable } from "../../api/types";
import { Empty } from "../../components/Empty";
import { Loader } from "../../components/Loader";
import { useResource } from "../../lib/hooks";
import { ChartCard } from "./ChartCard";
import "./results.css";

export function ResultsPage() {
  return (
    <div className="page">
      <div className="card results">
        <ResultsBody />
      </div>
    </div>
  );
}

function ResultsBody() {
  const results = useResource(api.results, []);
  if (!results.data) return results.error ? <p className="alert results__error">{results.error.message}</p> : <Loader text="Loading results" />;
  const { headline = [], charts = [], tables = [] } = results.data;
  if (!headline.length && !charts.length && !tables.length)
    return <Empty title="No benchmark results yet.">They appear here once the benchmark has run on the held-out mails.</Empty>;
  return (
    <>
      <h1>Results</h1>
      {headline.length > 0 && (
        <div className="tiles">
          {headline.map((h) => (
            <div key={h.label} className="card tile">
              <p className="tile__label">{h.label}</p>
              <p className="tile__value">{h.value}</p>
              {h.note && <p className="tile__note">{h.note}</p>}
            </div>
          ))}
        </div>
      )}
      {charts.length > 0 && (
        <div className="charts">
          {charts.map((c) => (
            <ChartCard key={c.id} chart={c} />
          ))}
        </div>
      )}
      {tables.map((t) => (
        <ResultTableView key={t.id} table={t} />
      ))}
    </>
  );
}

function ResultTableView({ table }: { table: ResultTable }) {
  return (
    <section className="card results__table">
      <h2>{table.title}</h2>
      <div className="results__scroll">
        <table className="grid">
          <thead>
            <tr>
              {table.columns.map((c) => (
                <th key={c}>{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, i) => (
              <tr key={i}>
                {table.columns.map((c, j) => {
                  const v = Array.isArray(row) ? row[j] : row[c];
                  return (
                    <td key={c} className={typeof v === "number" ? "num" : undefined}>
                      {v ?? ""}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
