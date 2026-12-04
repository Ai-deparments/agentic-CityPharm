/* The sign-in page's picture: the company at work, every department of it. The company's mark in the middle beats; a
   line draws itself to each department, which lights up in turn; then questions travel out along the lines and answers
   come back, and now and then one department asks another. SVG and CSS only (SMIL animateMotion for the travelling
   dots): no script runs it and the page's CSP is untouched; nothing moves for those who asked their system for less
   motion. */
import type { CSSProperties } from "react";

const W = 560;
const H = 440;
const CX = W / 2;
const CY = H / 2 - 6;
const COLORS = ["#3656f5", "#10935a", "#c56a12", "#8b5cf6", "#0ea5b7", "#d93d45", "#e0457b", "#64748b"];

interface Spot { x: number; y: number; edge: string }

/** Each department's place on an ellipse round the company, and the curved line to it. */
function spots(n: number): Spot[] {
  return Array.from({ length: n }, (_, k) => {
    const a = (-90 + (360 / n) * k + (k % 2 ? 8 : -6)) * (Math.PI / 180);
    const x = CX + Math.cos(a) * 205;
    const y = CY + Math.sin(a) * 150;
    const mx = (CX + x) / 2;
    const my = (CY + y) / 2;
    const len = Math.hypot(x - CX, y - CY) || 1;
    const bend = k % 2 ? 26 : -26;                         // alternate arcs, so the lines do not look like spokes
    const qx = mx + (-(y - CY) / len) * bend;
    const qy = my + ((x - CX) / len) * bend;
    return { x, y, edge: `M${CX} ${CY} Q${qx.toFixed(1)} ${qy.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)}` };
  });
}

const place = (d: number, c?: string): CSSProperties => ({ "--d": d, ...(c ? { "--c": c } : {}) }) as CSSProperties;

/** One dot travelling a line: out (a question) or back (an answer), fading in and out at the ends. */
function Message({ path, color, begin, dur, back }: { path: string; color: string; begin: number; dur: number; back?: boolean }) {
  const timing = { dur: `${dur}s`, begin: `${begin}s`, repeatCount: "indefinite" };
  return (
    <circle r={back ? 3.5 : 4.5} className="la-msg" style={place(0, color)}>
      <animateMotion {...timing} path={path} keyPoints={back ? "1;0" : "0;1"} keyTimes="0;1" calcMode="linear" />
      <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.12;.85;1" {...timing} />
    </circle>
  );
}

export function CompanyArt({ departments }: { departments: readonly string[] }) {
  const all = spots(departments.length);
  const across = all.length > 3 ? [[0, 2], [1, 4], [3, 6], [5, 7]].filter(([a, b]) => a < all.length && b < all.length) : [];
  const link = (a: Spot, b: Spot) => `M${a.x.toFixed(1)} ${a.y.toFixed(1)} Q${CX} ${CY} ${b.x.toFixed(1)} ${b.y.toFixed(1)}`;
  return (
    <svg className="la-art" viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
      <defs>
        <radialGradient id="la-fade">
          <stop offset="0" stopColor="#fff" />
          <stop offset=".55" stopColor="#fff" stopOpacity=".7" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </radialGradient>
        <mask id="la-soft"><rect width={W} height={H} fill="url(#la-fade)" /></mask>
      </defs>
      <g className="la-grid" mask="url(#la-soft)">
        {Array.from({ length: 9 }, (_, i) => <line key={`h${i}`} x1="0" x2={W} y1={28 + i * 50} y2={12 + i * 52} />)}
        {Array.from({ length: 12 }, (_, i) => <line key={`v${i}`} y1="0" y2={H} x1={14 + i * 50} x2={30 + i * 47} />)}
      </g>
      {across.map(([a, b], i) => (
        <path key={`x${i}`} d={link(all[a], all[b])} pathLength={1} className="la-link mo-draw" style={place(all.length + i)} />
      ))}
      {all.map((s, i) => (
        <g key={`e${i}`}>
          <path d={s.edge} className="la-edge-glow" />
          <path d={s.edge} pathLength={1} className="la-edge mo-draw" style={place(i)} />
        </g>
      ))}
      {all.map((s, i) => (
        <Message key={`q${i}`} path={s.edge} color={COLORS[i % COLORS.length]} begin={2.2 + i * 0.55} dur={3 + (i % 3) * 0.7} />
      ))}
      {all.map((s, i) => (
        <Message key={`a${i}`} path={s.edge} color={COLORS[i % COLORS.length]} begin={3.6 + i * 0.7} dur={3.4 + (i % 2) * 0.8} back />
      ))}
      {across.map(([a, b], i) => (
        <Message key={`m${i}`} path={link(all[a], all[b])} color={COLORS[a % COLORS.length]} begin={5 + i * 1.3} dur={4.5} />
      ))}
      {all.map((s, i) => (
        <g key={`n${i}`} className="la-node" style={place(i, COLORS[i % COLORS.length])}>
          <circle cx={s.x} cy={s.y} r="24" className="la-halo" />
          <circle cx={s.x} cy={s.y} r="14" className="la-ring" />
          <circle cx={s.x} cy={s.y} r="5" className="la-core" />
          <text x={s.x} y={s.y + (s.y > CY ? 42 : -32)} textAnchor="middle" className="la-label">{departments[i]}</text>
        </g>
      ))}
      <g className="la-hub">
        <circle cx={CX} cy={CY} r="36" className="la-hub-ping" />
        <circle cx={CX} cy={CY} r="36" className="la-hub-disc" />
        <polyline points={`${CX - 20} ${CY} ${CX - 11} ${CY} ${CX - 5} ${CY - 13} ${CX + 4} ${CY + 14} ${CX + 10} ${CY} ${CX + 20} ${CY}`}
                  pathLength={1} className="la-beat" />
      </g>
    </svg>
  );
}
