/* The Costs view's data (GET /api/monitor/costs?range=…, agentco/apps/pages/services/monitor.py Monitor.costs) and what
   the view works out from it as numbers: the shares, the prompt cache's part, a question's average price and the
   spending chart's drawing (money: no whole-number floor under its scale, as the questions chart has). */

export interface Tokens {
  input: number;
  output: number;
  cache_read: number;
  cache_write: number;
}

export interface CostBucket {
  /** "08:00" (today: 24 hours) or "2026-10-08" (7 or 30 days, on the company's clock), oldest first. */
  key: string;
  usd: number;
}

/** What started the work: a person's question, a schedule, a follow-up, the console, a voice message heard or
 *  spoken (`voice`), or a call outside any run (`other`). */
export type CostKind = "question" | "schedule" | "followup" | "console" | "voice" | "other" | string;

export interface CostsResponse {
  range: "today" | "7d" | "30d";
  since: string;
  now: string;
  series: CostBucket[];
  total: Tokens & { calls: number; cost: number };
  /** The same length of time just before the range. */
  prev_cost: number;
  spent_today: number;
  budget: number;
  /** Dearest first; `delegated`: the part spent in delegations under that work; `started`: how many such works began. */
  kinds: { kind: CostKind; calls: number; cost: number; delegated: number; started: number }[];
  /** Dearest first, at most 40. */
  agents: (Tokens & { agent: string; calls: number; cost: number; models: string[] })[];
  models: (Tokens & { model: string | null; calls: number; cost: number })[];
  /** The dearest work of the range with everything under it; `message`: the question it answered (opens it). */
  dearest: { run: number; agent: string; kind: CostKind; at: string | null; cost: number; runs: number; agents: number;
    steps: number; message: number | null; text: string | null }[];
  schedules: { agent: string; kind: CostKind; task: string; times: number; runs: number; cost: number }[];
}

/** The part of `whole` as a whole percentage; null when there is no whole. */
export function pct(part: number, whole: number): number | null {
  return whole > 0 ? Math.round((part / whole) * 100) : null;
}

/** How much of what the model read came from the prompt cache (read at a tenth of the price); null before any. */
export function cacheShare(t: Tokens): number | null {
  return pct(t.cache_read, t.input + t.cache_read + t.cache_write);
}

/** Everything the model read: new tokens, cache reads and cache writes. */
export function tokensIn(t: Tokens): number {
  return t.input + t.cache_read + t.cache_write;
}

/** A question's average price: what questions cost (their delegations included) over how many were asked. */
export function perQuestion(kinds: CostsResponse["kinds"]): number | null {
  const q = kinds.find((k) => k.kind === "question");
  return q && q.started ? q.cost / q.started : null;
}

/** The part of the range's spending each kind of work took (questions, schedules…), in the server's order. */
export function kindShare(d: CostsResponse, kind: CostKind): number | null {
  return pct(d.kinds.find((k) => k.kind === kind)?.cost ?? 0, d.total.cost);
}

/** What delegations spent, whatever started them. */
export function delegated(kinds: CostsResponse["kinds"]): number {
  return kinds.reduce((sum, k) => sum + k.delegated, 0);
}

export const CHART_H = 190;
const PAD_L = 46;
const PAD_B = 22;
const PAD_T = 8;

export interface CostColumn {
  key: string;
  hit: { x: number; y: number; width: number; height: number };
  x: number;
  bw: number;
  rx: number;
  /** null when nothing was spent. */
  bar: { y: number; height: number } | null;
  label: boolean;
}

export interface CostLayout {
  w: number;
  /** Three lines: 0, half and the top (the dearest bucket); one, at 0, while nothing was spent. */
  ticks: { v: number; y: number }[];
  columns: CostColumn[];
}

/** The spending chart drawn `width` units wide: a column per hour or day, its top the dearest bucket. */
export function layoutCosts(series: CostBucket[], width: number): CostLayout {
  const w = width;
  const top = Math.max(0, ...series.map((b) => b.usd));
  const max = top || 1;
  const step = (w - PAD_L) / Math.max(1, series.length);
  const bw = Math.max(2, Math.min(28, step * 0.62));
  const y = (v: number) => PAD_T + (CHART_H - PAD_T - PAD_B) * (1 - v / max);
  const every = Math.ceil(series.length / Math.max(4, Math.floor(w / 64)));
  const ticks = (top ? [0, top / 2, top] : [0]).map((v) => ({ v, y: y(v) }));
  const rx = Math.min(4, bw / 3);
  const columns = series.map((b, i): CostColumn => {
    const x = PAD_L + i * step + (step - bw) / 2;
    return {
      key: b.key,
      hit: { x: PAD_L + i * step, y: PAD_T, width: step, height: CHART_H - PAD_T - PAD_B },
      x, bw, rx,
      bar: b.usd > 0 ? { y: y(b.usd), height: Math.max(1, y(0) - y(b.usd)) } : null,
      label: i % every === 0,
    };
  });
  return { w, ticks, columns };
}

export const COST_AXIS = { left: PAD_L, labelX: PAD_L - 6, labelY: CHART_H - 6 };
