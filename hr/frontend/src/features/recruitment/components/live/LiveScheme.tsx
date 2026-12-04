import { useEffect, useLayoutEffect, useMemo, useRef, type KeyboardEvent } from "react";
import { useT } from "@/i18n";
import type { LiveNode } from "../../api/live-api";
import { curve, layout, type Layout, type Point } from "./layout";
import { RaufAgent } from "./RaufAgent";
import { prefersReducedMotion, type AgentState, type End, type Flight } from "./use-live";

const MOVE_MS = 650;
const FLY_MS = 950;
const WORKING = new Set(["think", "typing", "reading", "grading"]);

function cut(text: string, max: number): string {
  return text.length <= max ? text : `${text.slice(0, max - 1).trimEnd()}…`;
}

export function firstName(name: string): string {
  return name.split(" ")[0] || name;
}

/** A point that glides to its new place (a stage changed) instead of jumping; at once for less motion. `apply` writes
 * the SVG attribute itself (no inline style: the CSP is 'self'). */
function useGlide(target: Point, apply: (p: Point) => void) {
  const current = useRef<Point | null>(null);
  const write = useRef(apply);
  write.current = apply;
  useLayoutEffect(() => {
    const from = current.current;
    if (!from || prefersReducedMotion() || (from.x === target.x && from.y === target.y)) {
      current.current = target;
      write.current(target);
      return;
    }
    write.current(from);
    let frame = 0;
    const start = performance.now();
    const step = (now: number) => {
      const k = Math.min(1, (now - start) / MOVE_MS);
      const e = 1 - Math.pow(1 - k, 3);
      const p = { x: from.x + (target.x - from.x) * e, y: from.y + (target.y - from.y) * e };
      current.current = p;
      write.current(p);
      if (k < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target.x, target.y]);
}

function NodeLine({ agent, anchor, tone }: { agent: Point; anchor: Point; tone: string }) {
  const ref = useRef<SVGPathElement>(null);
  useGlide(anchor, (p) => ref.current?.setAttribute("d", curve(agent, p).d));
  return <path ref={ref} className={`lv-line lv-line--${tone}`} />;
}

interface CardProps {
  node: LiveNode;
  x: number;
  y: number;
  w: number;
  h: number;
  big: boolean;
  tone: string;
  selected: boolean;
  onPick: (id: number) => void;
}

function NodeCard({ node, x, y, w, h, big, tone, selected, onPick }: CardProps) {
  const t = useT();
  const ref = useRef<SVGGElement>(null);
  useGlide({ x, y }, (p) => ref.current?.setAttribute("transform", `translate(${Math.round(p.x)} ${Math.round(p.y)})`));
  const initials = node.name.split(" ").map((part) => part[0] ?? "").join("").slice(0, 2).toUpperCase();
  const progress = node.of > 0 ? `${Math.min(node.q, node.of)}/${node.of}` : "";
  // characters that fit beside the avatar and 3/7, by the width of the face at its size (live.css)
  const text = w - h - 8 - (progress ? (big ? 46 : 34) : 0);
  const room = Math.max(8, Math.floor(text / (big ? 8.1 : 7.2)));
  const jobRoom = Math.max(8, Math.floor(text / (big ? 7 : 6)));
  const r = big ? 17 : 13;
  const pick = () => onPick(node.id);
  const key = (event: KeyboardEvent<SVGGElement>) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      pick();
    }
  };
  return (
    <g ref={ref} className={`lv-card lv-card--${tone}${selected ? " lv-card--selected" : ""}`} role="button" tabIndex={0}
       aria-label={`${node.name}, ${node.job}${progress ? `, ${progress}` : ""}${tone === "quiet" ? `, ${t("jonli.quiet")}` : ""}`}
       onClick={pick} onKeyDown={key}>
      <rect className="lv-card-bg" width={w} height={h} rx={big ? 12 : 10} />
      <circle className="lv-card-avatar" cx={h / 2} cy={h / 2} r={r} />
      <text className="lv-card-initials" x={h / 2} y={h / 2 + (big ? 4.5 : 4)} textAnchor="middle">{initials}</text>
      <text className="lv-card-name" x={h} y={big ? 25 : 18}>{cut(node.name, room)}</text>
      <text className="lv-card-job" x={h} y={big ? 44 : 33}>{cut(node.job || "—", jobRoom)}</text>
      {progress && <text className="lv-card-progress" x={w - (big ? 14 : 10)} y={h / 2 + 5} textAnchor="end">{progress}</text>}
    </g>
  );
}

function Envelope({ flight, from, to, size, onDone }: { flight: Flight; from: Point | null; to: Point | null; size: number; onDone: (id: number) => void }) {
  const ref = useRef<SVGGElement>(null);
  useEffect(() => {
    if (!from || !to) {
      onDone(flight.id);
      return;
    }
    const path = curve(from, to);
    let frame = 0;
    const start = performance.now();
    const step = (now: number) => {
      const k = Math.min(1, (now - start) / FLY_MS);
      const e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
      const p = path.at(e);
      ref.current?.setAttribute("transform", `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)}) scale(${size})`);
      if (k < 1) frame = requestAnimationFrame(step);
      else onDone(flight.id);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flight.id]);
  if (!from || !to) return null;
  return (
    <g ref={ref} className="lv-envelope" transform={`translate(${from.x} ${from.y}) scale(${size})`} aria-hidden="true">
      <rect x={-9} y={-6.5} width={18} height={13} rx={2} />
      <path d="M-9 -6 L0 1.5 L9 -6" />
    </g>
  );
}

function Bubble({ text, at, narrow, scale, width, working }: { text: string; at: Point; narrow: boolean; scale: number; width: number; working: boolean }) {
  const h = narrow ? 32 : 40;
  const w = Math.min(narrow ? width - 16 : 520, Math.max(120, text.length * (narrow ? 7.1 : 8.6) + (narrow ? 30 : 40)));
  const x = Math.min(Math.max(at.x - w / 2, 8), width - w - 8);
  const y = narrow ? at.y - 138 : at.y - Math.round(70 * scale) - 50;
  const tail = Math.min(Math.max(at.x, x + 16), x + w - 16);
  return (
    <g className={`lv-bubble${working ? " lv-bubble--working" : ""}`} aria-hidden="true">
      <rect x={x} y={y} width={w} height={h} rx={h / 2} />
      <path d={`M${tail - 7} ${y + h - 1} L${tail} ${y + h + 7} L${tail + 7} ${y + h - 1}`} />
      <text x={x + w / 2} y={y + (narrow ? 21 : 26)} textAnchor="middle">{text}</text>
    </g>
  );
}

export interface SchemeProps {
  nodes: LiveNode[];
  counts: Partial<Record<string, number>>;
  agent: AgentState;
  bubble: string;
  flights: Flight[];
  onLanded: (id: number) => void;
  recent: Set<number>;
  quietBefore: number;
  /** The container's width in CSS pixels: a computer's picture is drawn at it, a phone's below 760 is scaled. */
  width: number;
  selected: number | null;
  onPick: (id: number) => void;
}

/** The live picture: Rauf in the middle with what he does in words, the candidates by stage around him, HR and Google
 * Meet beside; a line to each, an envelope along it for every message. */
export function LiveScheme(props: SchemeProps) {
  const t = useT();
  const { nodes, agent, width } = props;
  const plan: Layout = useMemo(() => layout(nodes, props.counts, width), [nodes, props.counts, width]);
  const narrow = plan.narrow;
  const big = !narrow;
  const anchors = useMemo(() => {
    const map = new Map<number, Point>();
    for (const zone of plan.zones) for (const p of zone.placed) map.set(p.node.id, p.anchor);
    return map;
  }, [plan]);
  const point = (end: End): Point | null => (end === "agent" ? plan.agent : end === "hr" ? plan.hr : anchors.get(end) ?? null);
  const working = WORKING.has(agent.mode);
  const toneOf = (node: LiveNode) => {
    if (agent.candidate === node.id && working) return "current";
    if (props.recent.has(node.id)) return "active";
    const last = node.lastAt ? Date.parse(node.lastAt) : 0;
    if (node.sector === "talk" && last < props.quietBefore) return "quiet";
    return "calm";
  };
  return (
    <svg className={`lv-svg${big ? " lv-svg--wide" : ""}`} viewBox={`0 0 ${plan.width} ${plan.height}`} role="img"
         aria-label={`${t("jonli.agent")} — ${props.bubble}`}>
      {plan.zones.map((zone) => (
        <g key={zone.sector} className={`lv-zone lv-zone--${zone.sector}`}>
          <rect className="lv-zone-bg" x={zone.box.x} y={zone.box.y} width={zone.box.w} height={zone.box.h} rx={16} />
          <circle className="lv-zone-dot" cx={zone.box.x + 18} cy={zone.box.y + (big ? 25 : 20)} r={big ? 5 : 4} />
          <text className="lv-zone-title" x={zone.box.x + (big ? 32 : 30)} y={zone.box.y + (big ? 30 : 24)}>
            {t(`jonli.sector.${zone.sector}` as "jonli.sector.talk")}
          </text>
          <text className="lv-zone-count" x={zone.box.x + zone.box.w - 16} y={zone.box.y + (big ? 30 : 24)} textAnchor="end">
            {zone.placed.length + zone.more}
            {zone.more > 0 ? ` · ${t("jonli.sector.more", { n: zone.more })}` : ""}
          </text>
          {zone.placed.length === 0 && (
            <text className="lv-zone-empty" x={zone.box.x + zone.box.w / 2} y={zone.box.y + (narrow ? 62 : 48 + 34)}
                  textAnchor="middle">{t("jonli.sector.empty")}</text>
          )}
        </g>
      ))}

      <g className="lv-lines">
        {plan.zones.flatMap((zone) => zone.placed).map(({ node, anchor }) => {
          const tone = toneOf(node);
          if (narrow && tone !== "current" && tone !== "active") return null;
          return <NodeLine key={node.id} agent={plan.agent} anchor={anchor} tone={tone} />;
        })}
        <path className={`lv-line lv-line--hr${agent.mode === "hr" ? " lv-line--current" : ""}`} d={curve(plan.agent, plan.hr).d} />
        {plan.meet && <path className="lv-line lv-line--calm" d={curve(plan.agent, plan.meet).d} />}
      </g>

      {plan.zones.flatMap((zone) => zone.placed).map(({ node, box }) => (
        <NodeCard key={node.id} node={node} x={box.x} y={box.y} w={box.w} h={box.h} big={big} tone={toneOf(node)}
                  selected={props.selected === node.id} onPick={props.onPick} />
      ))}

      <g className={`lv-side lv-side--hr${agent.mode === "hr" ? " lv-side--current" : ""}`}
         transform={`translate(${plan.hr.x} ${plan.hr.y})`}>
        <rect x={big ? -44 : -30} y={big ? -32 : -22} width={big ? 88 : 60} height={big ? 64 : 44} rx={big ? 16 : 12} />
        <text className="lv-side-title" y={big ? 7 : 4} textAnchor="middle">{t("jonli.hr")}</text>
        <text className="lv-side-sub" y={big ? 54 : 38} textAnchor="middle">{t("jonli.hrBot")}</text>
      </g>
      {plan.meet && (
        <g className="lv-side lv-side--meet" transform={`translate(${plan.meet.x} ${plan.meet.y})`}>
          <rect x={big ? -44 : -30} y={big ? -32 : -22} width={big ? 88 : 60} height={big ? 64 : 44} rx={big ? 16 : 12} />
          <path className="lv-meet-cam" transform={big ? "scale(1.45)" : undefined} d="M-12 -7 h16 a3 3 0 0 1 3 3 v8 a3 3 0 0 1 -3 3 h-16 a3 3 0 0 1 -3 -3 v-8 a3 3 0 0 1 3 -3 Z M7 -2 l8 -5 v14 l-8 -5 Z" />
          <text className="lv-side-sub" y={big ? 54 : 38} textAnchor="middle">{t("jonli.meet")}</text>
        </g>
      )}

      <g transform={`translate(${plan.agent.x} ${plan.agent.y})`}>
        <g transform={plan.scale === 1 ? undefined : `scale(${plan.scale})`}><RaufAgent mode={agent.mode} /></g>
        <text className="lv-agent-name" y={big ? Math.round(66 * plan.scale) + 26 : 88} textAnchor="middle">{t("jonli.agent")}</text>
        <text className="lv-agent-role" y={big ? Math.round(66 * plan.scale) + 45 : 104} textAnchor="middle">{t("jonli.agentRole")}</text>
      </g>
      <Bubble text={props.bubble} at={plan.agent} narrow={narrow} scale={plan.scale} width={plan.width} working={working} />

      <g className="lv-flights">
        {props.flights.map((flight) => (
          <Envelope key={flight.id} flight={flight} from={point(flight.from)} to={point(flight.to)} size={big ? 1.35 : 1} onDone={props.onLanded} />
        ))}
      </g>
    </svg>
  );
}
