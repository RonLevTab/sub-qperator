import type { Chart } from "../../api/types";
import { compact, formatInt } from "../../lib/format";
import { H, M, W, YAxis, seriesColor } from "./ChartParts";
import { linear, logTicks, logarithmic, niceTicks, type Format } from "./scale";

export function LineChart({ chart, value, tick }: { chart: Chart; value: Format; tick: Format }) {
  const points = chart.series.flatMap((s) => s.points ?? []);
  if (!points.length) return null;
  const xs = points.map((p) => p[0]);
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)];
  const log = chart.x_scale === "log" && x0 > 0;
  const x = (log ? logarithmic : linear)(x0, x1, M.left + 12, W - M.right - 12);
  const xTicks = log ? logTicks(x0, x1) : niceTicks(x1).filter((t) => t >= x0);
  const ticks = niceTicks(Math.max(0, ...points.map((p) => p[1])));
  const y = linear(0, ticks[ticks.length - 1], H - M.bottom, M.top);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={chart.title}>
      <YAxis ticks={ticks} y={y} format={tick} />
      {xTicks.map((t) => (
        <text key={t} className="chart__label" x={x(t)} y={H - 10} textAnchor="middle">
          {compact(t)}
        </text>
      ))}
      {chart.series.map((s, k) => {
        const line = [...(s.points ?? [])].sort((a, b) => a[0] - b[0]);
        return (
          <g key={s.name} className="chart__mark">
            <path
              d={line.map(([px, py], i) => `${i ? "L" : "M"}${x(px)},${y(py)}`).join("")}
              fill="none"
              stroke={seriesColor(k)}
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
            {line.map(([px, py]) => (
              <circle key={px} cx={x(px)} cy={y(py)} r={4} fill={seriesColor(k)} stroke="var(--surface)" strokeWidth={2}>
                <title>{`${s.name}: ${value(py)} at ${formatInt(px)}`}</title>
              </circle>
            ))}
          </g>
        );
      })}
    </svg>
  );
}
