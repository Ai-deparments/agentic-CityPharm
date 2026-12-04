// Pure helpers of the rating page (no React, no app imports: tested with vitest in frontend-hr/tests). They place what
// the server counted — a score is never computed here.
import type { AxisMeta, AxisValue, Grade, Pair } from "./types";

export type Tone = "ok" | "warn" | "bad" | "none";

/** The grade's colour, by meaning only: A'LO / YAXSHI ok, OʻRTA warn, PAST bad, no score none. */
export function toneOf(grade: Grade | null | undefined): Tone {
  if (grade === "alo" || grade === "yaxshi") return "ok";
  if (grade === "orta") return "warn";
  if (grade === "past") return "bad";
  return "none";
}

/** One axis' own score coloured by meaning: 70+ good, 50+ middling, below bad (the grade's colours: A'LO and YAXSHI are both good). */
export function toneOfScore(score: number | null | undefined): Tone {
  if (score === null || score === undefined) return "none";
  return score >= 70 ? "ok" : score >= 50 ? "warn" : "bad";
}

export function pick(locale: string, pair: Pair | null | undefined): string {
  if (!pair) return "";
  return locale === "ru" ? pair.ru || pair.uz : pair.uz;
}

/** The axis' page for this person and month: {ref} and {month} filled, each encoded. */
export function linkFor(axis: Pick<AxisMeta, "link">, ref: string, month: string): string {
  return axis.link.replace("{ref}", encodeURIComponent(ref)).replace("{month}", encodeURIComponent(month));
}

export interface RadarPoint {
  key: string;
  /** the spoke's end (score 100) */
  x: number;
  y: number;
  /** the label's anchor, a little outside the spoke */
  lx: number;
  ly: number;
  anchor: "start" | "middle" | "end";
  /** where the score sits on the spoke, null when the axis has no score */
  px: number | null;
  py: number | null;
}

/**
 * Spokes of a radar of `axes` (scored ones only) in a `size` square: the first points up, clockwise. A spoke whose axis
 * has no score gets no point (px/py null): the shape joins only the axes with data, so «no data» never reads as 0.
 */
export function radar(axes: readonly AxisMeta[], values: Record<string, AxisValue | undefined>, size: number, pad = 0): RadarPoint[] {
  const scored = axes.filter((a) => a.scored);
  const c = size / 2;
  const r = c - pad;
  return scored.map((a, i) => {
    const angle = -Math.PI / 2 + (2 * Math.PI * i) / scored.length;
    const cos = Math.cos(angle);
    const sin = Math.sin(angle);
    const v = values[a.key];
    const has = v?.status === "ok" && typeof v.score === "number";
    const share = has ? Math.max(0, Math.min(100, v!.score as number)) / 100 : 0;
    const round = (n: number) => Math.round(n * 100) / 100;
    return {
      key: a.key,
      x: round(c + r * cos),
      y: round(c + r * sin),
      lx: round(c + (r + 10) * cos),
      ly: round(c + (r + 10) * sin),
      anchor: Math.abs(cos) < 0.2 ? "middle" : cos > 0 ? "start" : "end",
      px: has ? round(c + r * share * cos) : null,
      py: has ? round(c + r * share * sin) : null,
    };
  });
}

/** The polygon of the points that have a score ("x,y x,y …"), or "" when fewer than one. */
export function shape(points: readonly RadarPoint[]): string {
  return points.filter((p) => p.px !== null && p.py !== null).map((p) => `${p.px},${p.py}`).join(" ");
}

/** Rings at 25 / 50 / 75 / 100 % as polygons through the spokes. */
export function rings(points: readonly RadarPoint[], size: number, steps = [0.25, 0.5, 0.75, 1]): string[] {
  const c = size / 2;
  return steps.map((s) => points.map((p) => `${Math.round((c + (p.x - c) * s) * 100) / 100},${Math.round((c + (p.y - c) * s) * 100) / 100}`).join(" "));
}
