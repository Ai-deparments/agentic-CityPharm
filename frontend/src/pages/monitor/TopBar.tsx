/* The bar over the views (monitor.html header.bar): the menu button of a narrow window, the view's title, whether the
   live stream is connected, the search (from any view it shows Live: "/" puts the cursor in it), and the range of
   the KPIs and the lists (today, 7 or 30 days; not on the data and settings views, nor on the Marketing analytics and
   messages: they read their own 30 days and conversations, and a period beside them that changes nothing would
   mislead). */
import { useEffect, useRef, useState, type RefObject } from "react";
import { Icon } from "../../components/Icon";
import { useMonitor } from "./context";
import { RANGES, viewTitle } from "./route";

const NO_RANGE = new Set(["bosh", "taminot", "taminot-order", "taminot-abc", "taminot-dead", "taminot-suppliers", "hr", "kamera", "kamera-events", "accounts", "botusers", "connections", "sheets", "knowledge", "departments", "marketing-analytics",
  "marketing-messages", "marketing-connections"]);

interface Props {
  conn: { kind: "" | "live" | "wait" | "bad"; message: string };
  onBurger: () => void;
  searchBox: RefObject<HTMLInputElement | null>;
  ready: boolean;
}

export function TopBar({ conn, onBurger, searchBox, ready }: Props) {
  const { t, route, filter, setRange } = useMonitor();
  const q = route.filters.q;
  const [text, setText] = useState(q);
  const timer = useRef<number | null>(null);
  useEffect(() => {                                        // the route's search (a link, Back, a cleared pill)
    setText((typed) => (typed.trim() === q ? typed : q));
  }, [q]);
  useEffect(() => () => {
    if (timer.current !== null) window.clearTimeout(timer.current);
  }, []);
  const search = (value: string) => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
    filter("q", value.trim());
  };
  const connText = { live: t.connLive, bad: t.connBad, wait: t.connWait, "": t.connStart }[conn.kind];
  return (
    <header className="bar">
      <button className="burger" id="burger" type="button" aria-label={t.menuLabel} onClick={onBurger}>
        <Icon name="menu" />
      </button>
      <h1 id="title">{viewTitle(t, route.view)}</h1>
      <span className={`conn ${conn.kind}`} id="conn" aria-live="polite" title={conn.kind === "bad" ? conn.message : ""}>
        <span className="dot" />
        <span id="conn-text">{connText}</span>
      </span>
      <label className="search">
        <span className="sr">{t.searchLabel}</span>
        <Icon name="search" />
        <input id="search" type="search" autoComplete="off" spellCheck={false} placeholder={t.search} ref={searchBox}
               value={text}
               onChange={(e) => {
                 const value = e.target.value;
                 setText(value);
                 if (timer.current !== null) window.clearTimeout(timer.current);
                 timer.current = window.setTimeout(() => {
                   timer.current = null;
                   if (value.trim() !== q) search(value);
                 }, 350);
               }}
               onKeyDown={(e) => {
                 if (e.key === "Enter") search(e.currentTarget.value);
                 if (e.key === "Escape") e.currentTarget.blur();
               }} />
        <kbd aria-hidden="true">/</kbd>
      </label>
      <div className="seg" id="range" role="group" hidden={NO_RANGE.has(route.view)}>
        {RANGES.map((r) => (
          <button key={r} type="button" data-range={r} className={ready && route.range === r ? "on" : undefined}
                  aria-pressed={route.range === r} onClick={() => setRange(r)}>
            {{ today: t.today, "7d": t.d7, "30d": t.d30 }[r]}
          </button>
        ))}
      </div>
    </header>
  );
}
