/* What is behind one number: the breakdown the system gave, today's readings and the last 30 days' closes (own SVG,
   no chart library), the source and when it was read. */
import { useEffect, useState } from "react";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import { ModalError } from "../Modal";
import { CardView } from "./Card";
import { formatAmount } from "./logic";
import { homeTexts } from "./texts";
import type { BlockDetail, Card } from "./types";

const W = 320;
const H = 90;

function Line({ points }: { points: number[] }) {
  if (points.length < 2) return null;
  const top = Math.max(...points) || 1;
  const d = points.map((v, i) => `${i ? "L" : "M"}${((i / (points.length - 1)) * W).toFixed(1)},${(H - (v / top) * (H - 6)).toFixed(1)}`);
  return <svg className="hm-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-hidden="true"><path d={d.join(" ")} pathLength={1} /></svg>;
}

function Bars({ points }: { points: number[] }) {
  if (!points.length) return null;
  const top = Math.max(...points) || 1;
  const w = W / points.length;
  return (
    <svg className="hm-chart bars" viewBox={`0 0 ${W} ${H}`} role="img" aria-hidden="true">
      {points.map((v, i) => {
        const h = (v / top) * (H - 6);
        return <rect key={i} x={i * w + 1} y={H - h} width={Math.max(1, w - 2)} height={h} />;
      })}
    </svg>
  );
}

function shown(value: BlockDetail["breakdown"][number]["value"], currency: string | null, lang: "en" | "uz"): string {
  if (value === null) return "—";
  if (typeof value === "number") return formatAmount(value, currency, lang);
  if (typeof value === "string") return value;
  return Object.entries(value).map(([cur, n]) => formatAmount(n, cur, lang)).join(" · ");
}

export function BlockDetailDialog({ card }: { card: Card }) {
  const { lang, server, f, closeModal } = useMonitor();
  const s = homeTexts[lang];
  const [detail, setDetail] = useState<BlockDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    server.get<BlockDetail>(`/api/business/block?id=${encodeURIComponent(card.id)}`, lang)
      .then(setDetail, (err) => setError(errorText(err)));
  }, [card.id, lang, server]);
  const d = detail;
  return (
    <div className="hm-detail">
      <h2>{card.name}</h2>
      <ModalError text={error} />
      <CardView card={d?.card ?? card} big onOpen={() => undefined} />
      {!d && !error && <p className="hint">{s.loading}</p>}
      {d && (
        <>
          {d.today.length > 1 && (<><h3>{s.today}</h3><Line points={d.today.map((p) => p.value)} /></>)}
          {d.days.length > 0 && (<><h3>{s.days}</h3><Bars points={d.days.map((p) => p.value)} /></>)}
          <h3>{s.behind}</h3>
          {d.breakdown.length ? (
            <table className="hm-table">
              <tbody>
                {d.breakdown.map((r, i) => (
                  <tr key={i}><td>{r.label}</td><td>{shown(r.value, d.card.currency, lang)}</td></tr>
                ))}
              </tbody>
            </table>
          ) : <p className="hint">{s.nothingBehind}</p>}
          <p className="hint">{`${s.source}: ${d.source} · ${fill(s.updated, { t: f.hhmm(d.at) })}`}</p>
        </>
      )}
      <div className="actions"><button type="button" className="btn" onClick={closeModal}>OK</button></div>
    </div>
  );
}
