import type { Chart } from "../../api/types";
import { H, M, W, YAxis, seriesColor } from "./ChartParts";
import { linear, niceTicks, type Format } from "./scale";

/** A column with a 4px rounded top, square at the baseline. */
const column = (x: number, top: number, width: number, base: number) => {
  const r = Math.max(0, Math.min(4, width / 2, base - top));
  return `M${x},${base}V${top + r}Q${x},${top} ${x + r},${top}H${x + width - r}Q${x + width},${top} ${x + width},${top + r}V${base}Z`;
};

const whisker = (x: number, lo: number, hi: number) => `M${x},${lo}V${hi}M${x - 4},${lo}H${x + 4}M${x - 4},${hi}H${x + 4}`;

export function BarChart({ chart, value, tick }: { chart: Chart; value: Format; tick: Format }) {
  const categories = chart.categories ?? [];
  const ticks = niceTicks(Math.max(0, ...chart.series.flatMap((s) => [...(s.values ?? []), ...(s.hi ?? [])])));
  const y = linear(0, ticks[ticks.length - 1], H - M.bottom, M.top);
  const band = (W - M.left - M.right) / Math.max(1, categories.length);
  const n = Math.max(1, chart.series.length);
  const bar = Math.max(4, Math.min(24, (band * 0.72 - 2 * (n - 1)) / n));
  const group = n * bar + 2 * (n - 1);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={chart.title}>
      <YAxis ticks={ticks} y={y} format={tick} />
      {categories.map((category, i) => {
        const left = M.left + band * i + (band - group) / 2;
        return (
          <g key={category}>
            {chart.series.map((s, k) => {
              const v = s.values?.[i];
              if (v == null) return null;
              const x = left + k * (bar + 2);
              const [lo, hi] = [s.lo?.[i], s.hi?.[i]];
              const range = lo != null && hi != null ? ` (${value(lo)} to ${value(hi)})` : "";
              return (
                <g key={s.name} className="chart__mark">
                  <path d={column(x, y(v), bar, y(0))} fill={seriesColor(k)}>
                    <title>{`${s.name}, ${category}: ${value(v)}${range}`}</title>
                  </path>
                  {range && <path className="chart__whisker" d={whisker(x + bar / 2, y(lo!), y(hi!))} />}
                </g>
              );
            })}
            <text className="chart__label" x={M.left + band * (i + 0.5)} y={H - 10} textAnchor="middle">
              {category}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
