/* The Live view (#live): who asks what, through which bot or app, how it was answered — as it happens. The KPIs of
   the range (on a department's or an agent's page: its own card instead, Summary.tsx), the work in progress, the
   status tabs and the filters set, then the questions, newest first, under a
   line for each of the company's days. More come as the list is scrolled down; new ones arrive at the top (or wait
   behind "N new" while the person reads further down). A click opens a question in the detail panel.
   The frame loads the list on every visit and the stream keeps it up to date (MonitorPage, feed.ts); this view
   shows it, asks for the next page, and lets the waiting new ones in. The old page: monitor.js renderKpis …
   renderWorking, checkSentinel, the #scroll listener. */
import { useCallback, useEffect, useMemo, useRef, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { useMonitor, type ViewProps } from "../context";
import { shownIds, type FeedState } from "../feed";
import { CardSkeletons, FeedCard, type CardEnv } from "./FeedCard";
import { Filters } from "./Filters";
import { Kpis } from "./Kpis";
import { Summary } from "./Summary";
import { Working } from "./Working";

/** The next page is asked for when the end of the list is this close below what is shown (px). */
const AHEAD = 600;
/** Within this of the top (px), the list is "at the top": new questions go straight in. */
const AT_TOP = 120;
/** "That's everything." only under a list longer than this. */
const END_AFTER = 6;

/** Whether a scroll may ask for (more of) the list: not while a page is on its way or when all are there, and not
 *  before the frame first asked for it — but again after a first page that failed (a 503 while the database is away):
 *  the old page asked for it again on the next scroll (the frame waits 3 s between tries). */
export function mayAskMore(feed: FeedState): boolean {
  return (feed.loaded || feed.failed) && !feed.loading && !feed.done;
}

export function LiveView({ active, visit }: ViewProps) {
  const monitor = useMonitor();
  const { t, f, meta, route, feed, live, scroller } = monitor;
  const list = useRef<HTMLDivElement>(null);
  const sentinel = useRef<HTMLDivElement>(null);
  const latest = useRef({ monitor, active });
  latest.current = { monitor, active };

  /* ------------------------------------------------------------ the next page, and the new ones at the top */
  const check = useCallback(() => {
    const { monitor: m, active: on } = latest.current;
    const box = m.scroller.current;
    const end = sentinel.current;
    if (!on || !box || !end || !mayAskMore(m.feed)) return;
    if (end.getBoundingClientRect().top < box.getBoundingClientRect().bottom + AHEAD) m.loadMore();
  }, []);

  useEffect(() => {
    const box = scroller.current;
    if (!active || !box) return;
    const scrolled = () => {
      check();
      const m = latest.current.monitor;
      if (box.scrollTop < AT_TOP && m.feed.pending.length) m.revealPending();
    };
    box.addEventListener("scroll", scrolled, { passive: true });
    return () => box.removeEventListener("scroll", scrolled);
  }, [active, scroller, check]);

  useEffect(() => {                                        // after each page that came: is the end still in sight?
    if (!active || !feed.loaded || feed.loading || feed.done) return;   // (one that failed: only the next scroll)
    const frame = window.requestAnimationFrame(check);
    return () => window.cancelAnimationFrame(frame);
  }, [active, feed.loaded, feed.loading, feed.done, feed.next, feed.epoch, check]);

  /* ------------------------------------------------------------ the open question's card comes into view */
  const shownItem = useRef(route.item);
  useEffect(() => {
    if (route.item === shownItem.current) return;
    shownItem.current = route.item;
    if (!route.item || !active) return;
    const card = list.current?.querySelector<HTMLElement>(`.card[data-id="${route.item}"]`);
    if (card && typeof card.scrollIntoView === "function") card.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [route.item, active]);

  /* ------------------------------------------------------------ what every card needs, the same between renders */
  const sub = meta?.provider === "claude-code";
  const person = useCallback((id: number, name: string) => latest.current.monitor.filter("person", id, name), []);
  const open = useCallback((id: number, push?: boolean) => {
    const m = latest.current.monitor;
    m.openItem(id, push ?? !m.route.item);
  }, []);
  const env = useMemo<CardEnv>(() => ({ t, f, sub, person, open }), [t, f, sub, person, open]);

  /* ------------------------------------------------------------ the list */
  const shown = shownIds(feed);
  const filtered = Object.values(route.filters).some(Boolean);
  const dayOf = useMemo(() => {                            // each question's company day, once per list change
    const out = new Map<number, string>();
    for (const [id, item] of feed.items) out.set(id, f.dayKey(item.at));
    return out;
  }, [feed.items, f]);
  const rows: ReactNode[] = [];
  const days = new Map<string, number>();
  let lastDay: string | null = null;
  for (const id of feed.order) {
    const item = feed.items.get(id);
    if (!item) continue;
    const day = dayOf.get(id) ?? f.dayKey(item.at);
    if (day !== lastDay) {
      const seen = days.get(day) ?? 0;
      days.set(day, seen + 1);
      rows.push(<div className="day" data-day={day} key={`day-${day}-${seen}`}>{f.dayLabel(item.at)}</div>);
      lastDay = day;
    }
    rows.push(
      <FeedCard key={id} item={item} live={item.status === "answering" ? live.get(id) : undefined}
                fresh={feed.fresh.has(id)} sel={route.item === id} gone={feed.gone.has(id)} env={env} />,
    );
  }

  return (
    <>
      {route.filters.dept || route.filters.agent ? <Summary /> : <Kpis />}
      <Working />
      <Filters ready={visit > 0} />
      <div className="feed" id="feed" aria-live="polite" ref={list}>
        {feed.pending.length > 0 && (
          <button type="button" className="more-pill" onClick={monitor.revealPending}>
            <Icon name="up" className="i sm" />
            <span>{fill(t.newOnes, { n: feed.pending.length })}</span>
          </button>
        )}
        {!feed.loaded ? (feed.loading ? <CardSkeletons /> : null)
          : feed.order.length ? rows
            : (
              <div className="empty">
                <div className="art"><Icon name={filtered ? "search" : "live"} /></div>
                <h3>{filtered ? t.noMatchTitle : t.noneTitle}</h3>
                <p>{filtered ? t.noMatchText : t.noneText}</p>
              </div>
            )}
      </div>
      <div className="sentinel" id="sentinel" ref={sentinel} />
      <div className="end" id="end" hidden={!(feed.loaded && feed.done && shown.length > END_AFTER)}>{t.endText}</div>
    </>
  );
}
