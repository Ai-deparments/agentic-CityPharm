/* One block of the business page: its name, the big number (other currencies small under it), the comparison and,
   when its system did not answer lately, since when it is not updated. A tap opens what is behind it. */
import { CountUp } from "../../../components/CountUp";
import { fill } from "../../../lib/i18n";
import { useMonitor } from "../context";
import { arrow, formatAmount } from "./logic";
import { homeTexts } from "./texts";
import type { Card } from "./types";

export function CardView({ card, big, onOpen }: { card: Card; big?: boolean; onOpen: (card: Card) => void }) {
  const { lang, f } = useMonitor();
  const when = (iso: string) => {                       // HH:MM today; the date too for an earlier day
    const p = f.parts(iso);
    return p && f.dayKey(iso) !== f.dayKey(Date.now()) ? `${f.dateShort(p)} ${f.hhmm(iso)}` : f.hhmm(iso);
  };
  const s = homeTexts[lang];
  const a = arrow(card.compare);
  const others = Object.entries(card.others);
  const against = card.compare.against === "yesterday_close" ? s.vsYesterday : s.vsWeek;
  return (
    <button type="button" className={big ? "hm-card big" : "hm-card"} data-card={card.id} onClick={() => onOpen(card)}>
      <span className="hm-name">{card.name}</span>
      <b className="hm-main"><CountUp text={formatAmount(card.main, card.currency, lang)} /></b>
      {others.length > 0 && (
        <span className="hm-others">{others.map(([cur, n]) => `+ ${formatAmount(n, cur, lang)}`).join(" · ")}</span>
      )}
      {card.compare.against !== "none" && (
        <span className="hm-compare">
          {card.compare.state === "none" ? <span className="none">{s.noHistory}</span> : (
            <>
              <span className={a.tone}>{`${a.symbol}${card.compare.pct !== null ? ` ${Math.abs(card.compare.pct)}%` : ""}`}</span>
              {` ${against}`}
            </>
          )}
        </span>
      )}
      {card.stale_since
        ? <span className="hm-stale">{fill(s.staleSince, { t: when(card.stale_since) })}</span>
        : <span className="hm-at">{when(card.at)}</span>}
    </button>
  );
}
