import type { ChartSeries } from "../../api/types";
import type { Format } from "./scale";
import "./charts.css";

export const W = 640;
export const H = 240;
export const M = { top: 14, right: 10, bottom: 30, left: 50 };

export const seriesColor = (index: number) => `var(--series-${(index % 8) + 1})`;

export function YAxis({ ticks, y, format }: { ticks: number[]; y: (v: number) => number; format: Format }) {
  return (
    <g className="chart__axis">
      {ticks.map((t) => (
        <g key={t}>
          <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} />
          <text x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end">
            {format(t)}
          </text>
        </g>
      ))}
    </g>
  );
}

export function Legend({ series }: { series: ChartSeries[] }) {
  return (
    <ul className="legend">
      {series.map((s, i) => (
        <li key={s.name}>
          <span className="legend__key" style={{ background: seriesColor(i) }} aria-hidden="true" />
          {s.name}
        </li>
      ))}
    </ul>
  );
}
