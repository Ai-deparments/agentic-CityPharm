/* The Insights view's data (GET /api/monitor/insights?range=…, agentco/apps/pages/services/monitor.py Monitor.insights) and the
   activity chart's drawing, worked out as numbers (monitor.js renderChart). */

export interface Bucket {
  /** "08:00" (today: 24 hours) or "2026-10-08" (7 or 30 days, on the company's clock), oldest first. */
  key: string;
  /** Questions, refused ones apart. */
  n: number;
  /** Failed or refused (so it can be more than n). */
  bad: number;
}

export interface InsightsResponse {
  range: "today" | "7d" | "30d";
  since: string;
  series: Bucket[];
  /** Questions per conversation agent, most first. */
  agents: { agent: string; questions: number; failed: number; refused: number }[];
  /** Per bot or app, most first; people = who asked through it. */
  fronts: { front: string; questions: number; people: number }[];
  /** Every turn an agent took (delegations, schedules and test questions too), most first, at most 40. */
  work: { agent: string; runs: number; delegations: number; scheduled: number; failed: number; seconds: number | null;
    steps: number; cost: number }[];
  tools: { name: string; calls: number; demo: number; errors: number; system: string | null }[];
  models: { model: string | null; calls: number; input: number; output: number; cache_read: number; cost: number }[];
  /** Sparse: d = ISO weekday (Monday 1), h = the hour on the company's clock. */
  hours: { d: number; h: number; n: number }[];
}

export const CHART_H = 190;
const PAD_L = 30;
const PAD_B = 22;
const PAD_T = 8;

export interface ChartColumn {
  key: string;
  /** The column's hover area: the whole plot's height. */
  hit: { x: number; y: number; width: number; height: number };
  /** Where the bars stand. */
  x: number;
  bw: number;
  rx: number;
  /** The blue bar (the questions) and the red one over it (failed or refused, at most as tall as the blue one), from
   *  the baseline; null when 0. */
  bar: { y: number; height: number } | null;
  bad: { y: number; height: number } | null;
  /** An x-axis label under every few columns. */
  label: boolean;
}

export interface ChartLayout {
  w: number;
  ticks: { v: number; y: number }[];
  columns: ChartColumn[];
}

/** The chart drawn `w` units wide (the box's width; at least 280). As the old page: the scale's top is the most
 *  questions in a bucket (`n` only, never the red count), and the red bar is never taller than the blue one (the whole
 *  plot when there is no blue one). Unlike the old page it stands on the baseline (it floated at y(bad) when there
 *  were more failed or refused than questions) and never rises above the plot (over the panel's heading). */
export function layoutChart(series: Bucket[], width: number): ChartLayout {
  const w = width;
  const max = Math.max(1, ...series.map((b) => b.n));
  const step = (w - PAD_L) / Math.max(1, series.length);
  const bw = Math.max(2, Math.min(28, step * 0.62));
  const y = (v: number) => PAD_T + (CHART_H - PAD_T - PAD_B) * (1 - v / max);
  const every = Math.ceil(series.length / Math.max(4, Math.floor(w / 64)));
  const ticks = [...new Set([0, Math.ceil(max / 2), max])].map((v) => ({ v, y: y(v) }));
  const rx = Math.min(4, bw / 3);
  const columns = series.map((b, i): ChartColumn => {
    const x = PAD_L + i * step + (step - bw) / 2;
    const red = Math.min(b.bad, b.n || b.bad, max);
    return {
      key: b.key,
      hit: { x: PAD_L + i * step, y: PAD_T, width: step, height: CHART_H - PAD_T - PAD_B },
      x, bw, rx,
      bar: b.n ? { y: y(b.n), height: Math.max(0, y(0) - y(b.n)) } : null,
      bad: b.bad ? { y: y(red), height: Math.max(0, y(0) - y(red)) } : null,
      label: i % every === 0,
    };
  });
  return { w, ticks, columns };
}

export const AXIS = { left: PAD_L, labelX: PAD_L - 6, labelY: CHART_H - 6 };
