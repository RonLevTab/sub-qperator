import type { Chart } from "../../api/types";
import { compact, formatInt } from "../../lib/format";

export type Format = (v: number) => string;

export const linear = (d0: number, d1: number, r0: number, r1: number) => (v: number) =>
  d1 === d0 ? (r0 + r1) / 2 : r0 + ((v - d0) / (d1 - d0)) * (r1 - r0);

export const logarithmic = (d0: number, d1: number, r0: number, r1: number) => {
  const scale = linear(Math.log10(d0), Math.log10(d1), r0, r1);
  return (v: number) => scale(Math.log10(v));
};

/** Round ticks from 0 to at least `max`, about `count` of them. */
export function niceTicks(max: number, count = 5): number[] {
  if (!(max > 0)) return [0, 1];
  const raw = max / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= raw) ?? raw;
  const n = Math.ceil(max / step - 1e-9);
  return Array.from({ length: n + 1 }, (_, i) => +(i * step).toPrecision(12));
}

/** Ticks at 1, 2 and 5 times each power of ten inside the range; powers alone when that is too many. */
export function logTicks(min: number, max: number): number[] {
  const ticks: number[] = [];
  for (let k = Math.floor(Math.log10(min)); k <= Math.ceil(Math.log10(max)); k++) {
    for (const m of [1, 2, 5]) {
      const v = m * 10 ** k;
      if (v >= min && v <= max) ticks.push(v);
    }
  }
  return ticks.length > 8 ? ticks.filter((v) => Number.isInteger(Math.log10(v))) : ticks;
}

const values = (chart: Chart) =>
  chart.series.flatMap((s) => [...(s.values ?? []), ...(s.hi ?? []), ...(s.points ?? []).map((p) => p[1])]);

/** How a chart prints its values and ticks. A percent chart may carry fractions (0.82) or percents (82). */
export function formats(chart: Chart): { value: Format; tick: Format } {
  if (chart.y_format === "percent") {
    const k = values(chart).every((v) => Math.abs(v) <= 1) ? 100 : 1;
    return { value: (v) => `${(v * k).toFixed(1)}%`, tick: (v) => `${+(v * k).toFixed(1)}%` };
  }
  const plain = (v: number) => (Math.abs(v) >= 1000 ? formatInt(v) : String(+v.toFixed(3)));
  return { value: plain, tick: (v) => (Math.abs(v) >= 1000 ? compact(v) : String(+v.toFixed(3))) };
}
