import type { Chart } from "../../api/types";
import { formatInt } from "../../lib/format";
import { BarChart } from "../../components/charts/BarChart";
import { Legend } from "../../components/charts/ChartParts";
import { LineChart } from "../../components/charts/LineChart";
import { formats, type Format } from "../../components/charts/scale";

export function ChartCard({ chart }: { chart: Chart }) {
  const { value, tick } = formats(chart);
  return (
    <figure className="card chartcard">
      <figcaption className="chartcard__title">{chart.title}</figcaption>
      {chart.kind === "bar" ? <BarChart chart={chart} value={value} tick={tick} /> : <LineChart chart={chart} value={value} tick={tick} />}
      {chart.series.length > 1 && <Legend series={chart.series} />}
      {chart.note && <p className="chartcard__note">{chart.note}</p>}
      <details className="chartcard__data">
        <summary>Numbers</summary>
        <ChartTable chart={chart} value={value} />
      </details>
    </figure>
  );
}

function ChartTable({ chart, value }: { chart: Chart; value: Format }) {
  const interval = (lo?: number, hi?: number) => (lo != null && hi != null ? ` (${value(lo)} to ${value(hi)})` : "");
  if (chart.kind === "line")
    return (
      <table className="grid">
        <tbody>
          {chart.series.flatMap((s) =>
            (s.points ?? []).map(([px, py]) => (
              <tr key={`${s.name}-${px}`}>
                <th scope="row">{s.name}</th>
                <td className="num">{formatInt(px)}</td>
                <td className="num">{value(py)}</td>
              </tr>
            )),
          )}
        </tbody>
      </table>
    );
  return (
    <table className="grid">
      <thead>
        <tr>
          <th />
          {chart.series.map((s) => (
            <th key={s.name}>{s.name}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {(chart.categories ?? []).map((c, i) => (
          <tr key={c}>
            <th scope="row">{c}</th>
            {chart.series.map((s) => (
              <td key={s.name} className="num">
                {s.values?.[i] != null && value(s.values[i]) + interval(s.lo?.[i], s.hi?.[i])}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
