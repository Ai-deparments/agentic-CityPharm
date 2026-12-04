// Where everything stands on the picture: Rauf in the middle, the four stages around him, HR and Google Meet beside.
// Wide (a computer): drawn at the container's own width, one unit = one CSS pixel, so the text has its real size
// (live.css); the stages on both sides, each as tall as what it holds. Narrow (a phone, under 760 px): one column under
// Rauf in a 360-unit picture scaled to the screen.
import { SECTORS, type LiveNode, type Sector } from "../../api/live-api";

export interface Point { x: number; y: number }
export interface Box extends Point { w: number; h: number }
export interface Placed { node: LiveNode; box: Box; anchor: Point }
export interface Zone { sector: Sector; box: Box; placed: Placed[]; more: number }
export interface Layout {
  width: number;
  height: number;
  narrow: boolean;
  /** Rauf's size: 1 on a phone, larger on a computer. */
  scale: number;
  agent: Point;
  hr: Point;
  meet: Point | null;
  zones: Zone[];
}

export const NARROW_BELOW = 760;

interface Metrics { cardH: number; gap: number; head: number; pad: number }
const SMALL: Metrics = { cardH: 42, gap: 8, head: 38, pad: 12 };
const LARGE: Metrics = { cardH: 56, gap: 10, head: 48, pad: 14 };
const CARD_MIN = 230;     // a card on a computer is never narrower: the name, the vacancy and 3/7 fit at 13–14 px
const MAX_ROWS = 5;       // then «ещё n»
const EMPTY_H = 60;       // an empty stage keeps room for «hozircha hech kim»
const SCALE = 1.55;       // Rauf on a computer

function place(sector: Sector, box: Box, nodes: LiveNode[], columns: number, rows: number, total: number,
               side: "left" | "right" | "top", m: Metrics): Zone {
  const cardW = (box.w - m.pad * 2 - m.gap * (columns - 1)) / columns;
  const shown = nodes.slice(0, columns * rows);
  const placed = shown.map((node, i) => {
    const col = i % columns;
    const row = Math.floor(i / columns);
    const card: Box = { x: box.x + m.pad + col * (cardW + m.gap), y: box.y + m.head + row * (m.cardH + m.gap),
                        w: cardW, h: m.cardH };
    const anchor = side === "left" ? { x: card.x + card.w, y: card.y + card.h / 2 }
      : side === "right" ? { x: card.x, y: card.y + card.h / 2 }
      : { x: card.x + 20, y: card.y };
    return { node, box: card, anchor };
  });
  return { sector, box, placed, more: Math.max(0, total - placed.length) };
}

function narrowLayout(nodes: LiveNode[], counts: Partial<Record<Sector, number>>, online: boolean): Layout {
  const width = 360;
  const m = SMALL;
  let y = 300;
  const zones: Zone[] = [];
  for (const s of SECTORS) {
    const list = nodes.filter((n) => n.sector === s);
    const rows = Math.max(1, Math.min(list.length, 6));
    const h = m.head + rows * (m.cardH + m.gap) + m.pad - m.gap;
    zones.push(place(s, { x: 8, y, w: width - 16, h }, list, 1, rows, Math.max(counts[s] ?? 0, list.length), "top", m));
    y += h + 12;
  }
  return { width, height: y + 4, narrow: true, scale: 1, agent: { x: 150, y: 168 }, hr: { x: 300, y: 236 },
           meet: online ? { x: 300, y: 128 } : null, zones };
}

export function layout(nodes: LiveNode[], counts: Partial<Record<Sector, number>>, measured: number): Layout {
  const online = nodes.some((n) => n.online);
  if (measured < NARROW_BELOW) return narrowLayout(nodes, counts, online);
  const m = LARGE;
  const width = Math.round(measured);
  const centre = Math.round(Math.min(400, Math.max(300, width * 0.27)));
  const sideW = Math.floor((width - centre) / 2);
  const columns = Math.max(1, Math.min(3, Math.floor((sideW - m.pad * 2 + m.gap) / (CARD_MIN + m.gap))));
  const by = (s: Sector) => nodes.filter((n) => n.sector === s);
  const rowsOf = (s: Sector) => Math.min(MAX_ROWS, Math.ceil(by(s).length / columns));
  const heightOf = (s: Sector) => {
    const rows = rowsOf(s);
    return rows === 0 ? m.head + EMPTY_H : m.head + rows * (m.cardH + m.gap) - m.gap + m.pad;
  };
  // each side is its own column: a stage is exactly as tall as what it holds
  const between = 16;
  const right = width - sideW;
  const boxes: Record<Sector, Box> = {
    talk: { x: 0, y: 0, w: sideW, h: heightOf("talk") },
    waiting: { x: 0, y: heightOf("talk") + between, w: sideW, h: heightOf("waiting") },
    hr: { x: right, y: 0, w: sideW, h: heightOf("hr") },
    invited: { x: right, y: heightOf("hr") + between, w: sideW, h: heightOf("invited") },
  };
  const sides = Math.max(boxes.waiting.y + boxes.waiting.h, boxes.invited.y + boxes.invited.h);
  const zones = SECTORS.map((s) => place(s, boxes[s], by(s), columns, Math.max(1, rowsOf(s)),
                                         Math.max(counts[s] ?? 0, by(s).length), s === "talk" || s === "waiting" ? "left" : "right", m));

  // the middle, from the top: Google Meet, the bubble, Rauf with his name, HR at the bottom
  const cx = Math.round(width / 2);
  const above = Math.round(70 * SCALE) + 62;            // the bubble over his head
  const below = Math.round(66 * SCALE) + 48;            // his name and role under the floor
  const top = online ? 112 : 10;
  const agentY = Math.max(top + above, Math.round(sides / 2) - 20);
  const hrY = Math.max(agentY + below + 56, sides - 56);
  const height = Math.max(sides, hrY + 58);
  return { width, height, narrow: false, scale: SCALE, agent: { x: cx, y: agentY }, hr: { x: cx, y: hrY },
           meet: online ? { x: cx, y: 40 } : null, zones };
}

/** The line from Rauf to a point: a soft curve (a quadratic Bézier), as a path and as a function along it. */
export function curve(from: Point, to: Point): { d: string; at: (t: number) => Point } {
  const control = { x: (from.x + to.x) / 2, y: from.y + (to.y - from.y) * 0.15 };
  const at = (t: number) => ({
    x: (1 - t) * (1 - t) * from.x + 2 * (1 - t) * t * control.x + t * t * to.x,
    y: (1 - t) * (1 - t) * from.y + 2 * (1 - t) * t * control.y + t * t * to.y,
  });
  const r = (v: number) => Math.round(v * 10) / 10;
  return { d: `M${r(from.x)} ${r(from.y)} Q${r(control.x)} ${r(control.y)} ${r(to.x)} ${r(to.y)}`, at };
}
