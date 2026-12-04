/* The monitor (/, agentco ui): who asks what, through which bot or app, how each question was answered — live — and,
   for those allowed, the company's data, departments, bot users, groups and web accounts. This is the frame: the nav,
   the bar, where the page is (the address after #), the stream of what happens, the KPIs, the dialogs and the
   keyboard; each view is its own folder. The old page (agentco/ui/static/monitor.js) did all of this; docs/decisions/015. */
import { DrillHost } from "./taminot/Drill";
import { useCallback, useEffect, useMemo, useReducer, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Icon } from "../../components/Icon";
import { ApiError, getJson, heldKey, loadMe, postFile, postJson, readKey, type Me } from "../../lib/api";
import { saveLang, savedLang, type Lang } from "../../lib/i18n";
import { navigate, signInPath } from "../../lib/navigate";
import { recall, remember } from "../../lib/storage";
import { errorText } from "./bits";
import { MonitorContext, type Monitor, type NavCount, type Server, type ViewProps } from "./context";
import { EMPTY_FEED, feedReducer, shownIds } from "./feed";
import { makeFormat } from "./format";
import { ModalFrame } from "./Modal";
import { ViewBoundary } from "./ViewBoundary";
import { Nav } from "./Nav";
import {
  homeView, isRange, NO_FILTERS, parseRoute, routeString, sameList, viewName, VIEWS, withFilter,
  type FilterKey, type Range, type Route, type View,
} from "./route";
import { texts } from "./texts";
import { TopBar } from "./TopBar";
import type { Card, FeedPage, Live, Meta, Permission, Stats, StreamEvent } from "./types";
import { AccountsView } from "./accounts/AccountsView";
import { BotUsersView } from "./botusers/BotUsersView";
import { ConnectionsView } from "./connections/ConnectionsView";
import { CostsView } from "./costs/CostsView";
import { DepartmentsView } from "./departments/DepartmentsView";
import { DetailPanel } from "./detail/DetailPanel";
import { GroupsView } from "./groups/GroupsView";
import { InsightsView } from "./insights/InsightsView";
import { KnowledgeView } from "./knowledge/KnowledgeView";
import { LiveView } from "./live/LiveView";
import { HomeView } from "./home/HomeView";
import { PeopleView } from "./people/PeopleView";
import { RolesView } from "./roles/RolesView";
import { SheetsView } from "./sheets/SheetsView";
import { StaffView } from "./staff/StaffView";
import { MarketingAnalyticsView } from "./marketing/MarketingViews";
import { MarketingConnectionsView } from "./marketing/MarketingConnections";
import { SellerDesk } from "./seller/SellerDesk";
import { BoshView } from "./bosh/BoshView";
import { HrView } from "./hr/HrView";
import { TaminotAbc, TaminotDead, TaminotHome, TaminotOrder, TaminotSuppliers } from "./taminot/TaminotViews";
import { KameraEvents, KameraHome } from "./kamera/KameraViews";

const VIEW_COMPONENTS: Record<View, (props: ViewProps) => ReactNode> = {
  home: HomeView, live: LiveView, people: PeopleView, botusers: BotUsersView, roles: RolesView, groups: GroupsView, staff: StaffView,
  insights: InsightsView,
  costs: CostsView, departments: DepartmentsView, accounts: AccountsView, connections: ConnectionsView,
  sheets: SheetsView, knowledge: KnowledgeView,
  "marketing-analytics": MarketingAnalyticsView, "marketing-messages": SellerDesk,
  "marketing-connections": MarketingConnectionsView,
  bosh: BoshView, taminot: TaminotHome, "taminot-order": TaminotOrder, "taminot-abc": TaminotAbc, "taminot-dead": TaminotDead,
  "taminot-suppliers": TaminotSuppliers, hr: HrView, kamera: KameraHome, "kamera-events": KameraEvents,
};

const RANGE_KEY = "agentco-range";
const FIRST_ROUTE: Route = { view: "live", filters: NO_FILTERS, range: "today", item: null };
const NO_VISITS = Object.fromEntries(VIEWS.map((v) => [v, 0])) as Record<View, number>;
const STATS_EVERY = 60000;
const STATS_SOON = 2500;
const AT_TOP = 120;

function savedRange(): Range | null {
  const kept = recall(RANGE_KEY);
  return isRange(kept) ? kept : null;
}

type Problem = { source: string; text: string; at: number };

export function MonitorPage() {
  const [lang, setLang] = useState<Lang>(() => savedLang() ?? "en");
  const t = texts[lang];
  const [me, setMe] = useState<Me | null>(null);
  const meRef = useRef<Me | null>(null);
  meRef.current = me;
  const [meta, setMeta] = useState<Meta | null>(null);
  const skew = useRef(0);
  const now = useCallback(() => Date.now() + skew.current, []);
  const f = useMemo(() => makeFormat(lang, t, meta, now), [lang, t, meta, now]);
  const can = useCallback((p: Permission) => Boolean(me?.permissions.includes(p)), [me]);

  /* ---------------------------------------------------------------- feedback: toast, banner, dialogs */
  const [toastState, setToast] = useState<{ text: string; on: boolean; key: number }>({ text: "", on: false, key: 0 });
  const toast = useCallback((text: string) => setToast((old) => ({ text, on: true, key: old.key + 1 })), []);
  useEffect(() => {
    if (!toastState.on) return;
    const timer = window.setTimeout(() => setToast((old) => ({ ...old, on: false })), 1800);
    return () => window.clearTimeout(timer);
  }, [toastState.key, toastState.on]);

  const [problems, setProblems] = useState<Record<string, Problem>>({});
  const problemAt = useRef(0);
  const problem = useCallback((source: string, err: unknown) => {
    setProblems((old) => {
      if (!err) {
        if (!(source in old)) return old;
        const next = { ...old };
        delete next[source];
        return next;
      }
      problemAt.current += 1;
      return { ...old, [source]: { source, text: errorText(err), at: problemAt.current } };
    });
  }, []);

  const [modal, setModal] = useState<{ content: ReactNode; wide: boolean; sheet: boolean; key: number } | null>(null);
  const dialogOpen = useRef(false);
  dialogOpen.current = modal !== null;
  const signInLater = useRef(false);
  useEffect(() => {                                        // the dialog closed: now to the sign-in page, if asked
    if (!modal && signInLater.current) {
      signInLater.current = false;
      navigate.to(signInPath());
    }
  }, [modal]);
  const openModal = useCallback((content: ReactNode, opts?: { wide?: boolean; sheet?: boolean }) =>
    setModal((old) => ({ content, wide: Boolean(opts?.wide), sheet: Boolean(opts?.sheet), key: (old?.key ?? 0) + 1 })), []);
  const closeModal = useCallback(() => setModal(null), []);

  /* ---------------------------------------------------------------- the server */
  const langRef = useRef(lang);
  langRef.current = lang;
  const server = useMemo<Server>(() => {
    const guard = async <T,>(work: Promise<T>): Promise<T> => {
      try {
        const data = await work;
        const at = (data as { now?: unknown } | null)?.now;
        if (typeof at === "string" && !Number.isNaN(Date.parse(at))) skew.current = Date.parse(at) - Date.now();
        return data;
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          if (dialogOpen.current) signInLater.current = true;
          else navigate.to(signInPath());
        }
        if (err instanceof ApiError && err.code === "network") {
          throw new ApiError(texts[langRef.current].noServer, 0, "network");
        }
        throw err;
      }
    };
    return {
      get: <T,>(path: string, l?: Lang) => guard(getJson<T>(path, l)),
      post: <T,>(path: string, body: unknown, l?: Lang) => guard(postJson<T>(path, body, l)),
      upload: <T,>(path: string, file: Blob) => guard(postFile<T>(path, file)),
    };
  }, []);

  /* ---------------------------------------------------------------- where the page is */
  const [route, setRouteState] = useState<Route>(FIRST_ROUTE);
  const routeRef = useRef(route);
  const setRoute = useCallback((next: Route) => {
    routeRef.current = next;
    setRouteState(next);
  }, []);
  const [visits, setVisits] = useState(NO_VISITS);
  const [shownViews, setShownViews] = useState<Set<View>>(() => new Set());
  const [ready, setReady] = useState(false);            // me and meta are here and the first route is applied
  const lastRoute = useRef("");
  const pushedAt = useRef<string | null>(null);         // the list the question was opened over, with a history entry
  const scroller = useRef<HTMLDivElement>(null);
  const [navOpen, setNavOpen] = useState(false);
  // a wide window: the menu button hides or shows the sidebar, remembered by this browser (a narrow one: the drawer)
  const [navHidden, setNavHidden] = useState(() => recall("agentco-nav-hidden") === "1");
  const burger = () => {
    if (typeof window.matchMedia === "function" && window.matchMedia("(min-width: 961px)").matches) {
      setNavHidden((hidden) => {
        remember("agentco-nav-hidden", hidden ? null : "1");
        return !hidden;
      });
    } else {
      setNavOpen((open) => !open);
    }
  };
  const [menuOpen, setMenuOpen] = useState(false);
  const [itemChanged, setItemChanged] = useState(0);

  const writeRoute = useCallback((next: Route, push: boolean) => {
    const target = routeString(next, true);
    lastRoute.current = target;
    if (push) window.history.pushState({ item: next.item }, "", target);
    else window.history.replaceState(window.history.state, "", target);
  }, []);

  /* ---------------------------------------------------------------- the KPIs */
  const [stats, setStats] = useState<Stats | null>(null);
  const statsSeq = useRef(0);
  const loadStats = useCallback(async () => {
    if (!meRef.current?.permissions.includes("monitor.view")) return;      // the business page alone: no conversations
    const seq = ++statsSeq.current;
    try {
      const found = await server.get<Stats>(`/api/monitor/stats?range=${routeRef.current.range}`);
      if (seq !== statsSeq.current) return;              // an older range's answer, arriving late
      setStats(found);
      problem("stats", null);
    } catch (err) {
      if (seq === statsSeq.current && err instanceof ApiError && err.status === 503) problem("stats", err);
    }
  }, [server, problem]);
  const statsTimer = useRef<number | null>(null);
  const statsSoon = useCallback(() => {
    if (statsTimer.current !== null) return;
    statsTimer.current = window.setTimeout(() => {
      statsTimer.current = null;
      void loadStats();
    }, STATS_SOON);
  }, [loadStats]);

  /* ---------------------------------------------------------------- the Live view's questions */
  const [feed, dispatch] = useReducer(feedReducer, EMPTY_FEED);
  const feedRef = useRef(feed);
  feedRef.current = feed;
  const epoch = useRef(0);
  const inFlight = useRef(false);
  const failedAt = useRef(0);

  const loadPage = useCallback(async (reset: boolean): Promise<Card[] | null> => {
    const current = feedRef.current;
    if (reset) {
      epoch.current += 1;
      inFlight.current = false;
      dispatch({ type: "reset", epoch: epoch.current });
    } else if (inFlight.current || current.done || (!current.loaded && !current.failed) || current.epoch !== epoch.current
      || (current.failed && Date.now() - failedAt.current < 3000)) {
      return null;
    }
    const mine = epoch.current;
    inFlight.current = true;
    dispatch({ type: "request", epoch: mine });
    const r = routeRef.current;
    const query = new URLSearchParams();
    const add = (key: string, value: string | number | null) => {
      if (value !== "" && value !== null) query.append(key, String(value));
    };
    add("status", r.filters.status);
    add("person", r.filters.person);
    add("front", r.filters.front);
    add("dept", r.filters.dept);
    add("agent", r.filters.agent);
    add("q", r.filters.q);
    add("range", r.range);
    add("before", reset ? "" : current.next);
    add("limit", 30);
    try {
      const page = await server.get<FeedPage>(`/api/monitor/feed?${query}`);
      if (mine !== epoch.current) return null;            // the filters changed meanwhile
      inFlight.current = false;
      problem("live", null);
      dispatch({ type: "page", epoch: mine, items: page.items, next: page.next });
      return page.items;
    } catch (err) {
      if (mine !== epoch.current) return null;
      inFlight.current = false;
      failedAt.current = Date.now();
      dispatch({ type: "failed", epoch: mine });
      if (err instanceof ApiError && (err.status === 503 || err.status === 500)) problem("live", err);
      return null;
    }
  }, [server, problem]);

  const loadMore = useCallback(() => void loadPage(false), [loadPage]);
  const mergeCard = useCallback((id: number, fields: Partial<Card>) => dispatch({ type: "merge", id, fields }), []);
  const revealPending = useCallback(() => {
    dispatch({ type: "reveal" });
    scroller.current?.scrollTo?.({ top: 0 });
  }, []);

  useEffect(() => {                                        // cards that no longer match fade out, then go
    if (!feed.gone.size) return;
    const timers = [...feed.gone].map((id) => window.setTimeout(() => dispatch({ type: "drop", id }), 340));
    return () => timers.forEach((timer) => window.clearTimeout(timer));
  }, [feed.gone]);

  /* ---------------------------------------------------------------- showing a route */
  const show = useCallback((next: Route, opts: { reload: boolean; rangeChanged: boolean }) => {
    const before = routeRef.current;
    const first = before.view !== next.view || !shownViews.has(next.view);
    setRoute(next);
    setShownViews((old) => (old.has(next.view) ? old : new Set(old).add(next.view)));
    if (first) scroller.current?.scrollTo?.({ top: 0, behavior: "instant" });
    if (document.scrollingElement?.scrollTop) document.scrollingElement.scrollTop = 0;
    setNavOpen(false);
    if (opts.reload || first) {
      setVisits((old) => ({ ...old, [next.view]: old[next.view] + 1 }));
      if (next.view === "live") void loadPage(true);
    }
    if (opts.rangeChanged || !stats) void loadStats();     // the sidebar's counts need them on every view
  }, [loadPage, loadStats, setRoute, shownViews, stats]);

  const applyRoute = useCallback(() => {
    const target = window.location.hash || `#${homeView(can)}`;          // no view in the address: home
    if (target === lastRoute.current) return;
    lastRoute.current = target;
    const next = parseRoute(target, can, savedRange(), meRef.current?.departments ?? null);
    const before = routeRef.current;
    show(next, { reload: !sameList(before, next), rangeChanged: before.range !== next.range });
    if (!next.item) pushedAt.current = null;
  }, [can, show]);

  const filter = useCallback((key: FilterKey, value: string | number, label?: string) => {
    const r = routeRef.current;
    const text = String(value ?? "");
    const v = key === "status" && text === r.filters.status ? "" : text;     // a status clicked again: off
    const next: Route = { ...r, view: "live", filters: withFilter(r.filters, key, v, label) };
    writeRoute(next, false);
    show(next, { reload: true, rangeChanged: false });
  }, [show, writeRoute]);

  const clearFilter = useCallback((key: FilterKey) => {
    const r = routeRef.current;
    const next: Route = { ...r, view: "live", filters: withFilter(r.filters, key, "") };
    writeRoute(next, false);
    show(next, { reload: true, rangeChanged: false });
  }, [show, writeRoute]);

  const setRange = useCallback((range: Range) => {
    const r = routeRef.current;
    if (range === r.range) return;
    remember(RANGE_KEY, range);
    const next: Route = { ...r, range };
    writeRoute(next, false);
    show(next, { reload: r.view !== "live" || r.filters.status === "flagged", rangeChanged: true });
  }, [show, writeRoute]);

  const openItem = useCallback((id: number, push: boolean) => {
    const r = routeRef.current;
    if (r.item === id) {                                   // the same question again: read it again
      setItemChanged((n) => n + 1);
      if (!push) return;
    }
    const next: Route = { ...r, item: id };
    setRoute(next);
    if (push) {
      pushedAt.current = routeString(r, false);
      writeRoute(next, true);
    } else {
      writeRoute(next, false);
    }
  }, [setRoute, writeRoute]);

  const closeItem = useCallback(() => {
    const r = routeRef.current;
    if (!r.item) return;
    const next: Route = { ...r, item: null };
    setRoute(next);
    const opened = pushedAt.current;
    pushedAt.current = null;
    if (opened !== null && opened === routeString(r, false)) {
      lastRoute.current = routeString(next, true);          // Back undoes the opening, and changes nothing else
      window.history.back();
    } else {
      writeRoute(next, false);
    }
  }, [setRoute, writeRoute]);

  const step = useCallback(async (dir: 1 | -1) => {
    const r = routeRef.current;
    if (!r.item) return;
    const ids = shownIds(feedRef.current);
    const at = ids.indexOf(r.item);
    if (at < 0) return;
    let id: number | undefined = ids[at + dir];
    if (!id && dir > 0 && !feedRef.current.done) {
      const page = await loadPage(false);
      id = page?.find((card) => !ids.includes(card.id))?.id;
    }
    if (id) openItem(id, false);
  }, [loadPage, openItem]);

  /* ---------------------------------------------------------------- work in progress and the nav's counts */
  const [live, setLive] = useState<{ byQuestion: Map<number, Live>; background: Live[]; all: number }>(
    { byQuestion: new Map(), background: [], all: 0 });
  const [navCounts, setNavCounts] = useState<Record<NavCount, number>>({ conn: 0, waiting: 0, groups: 0 });
  const setNavCount = useCallback((which: NavCount, n: number) =>
    setNavCounts((old) => (old[which] === n ? old : { ...old, [which]: n })), []);
  const [conn, setConn] = useState<{ kind: "" | "live" | "wait" | "bad"; message: string }>({ kind: "", message: "" });

  /* ---------------------------------------------------------------- start: who, the company, the route, the stream */
  useEffect(() => {
    readKey();
    void loadMe().then((found) => {
      if (!found || found.must_change_password) navigate.to(signInPath());
      else setMe(found);
    });
  }, []);

  useEffect(() => {
    if (!me) return;
    server.get<Meta>("/api/monitor/meta").then((found) => {
      setMeta(found);
      if (!savedLang()) setLang(found.language === "uz" ? "uz" : "en");
    }, (err) => {
      if (!(err instanceof ApiError && err.status === 401)) problem("meta", err);
    });
    if (me.permissions.includes("people.manage")) {      // people waiting at the bots, groups waiting for approval
      server.get<{ counts: { waiting: number } }>(`/api/people?lang=${langRef.current}`)
        .then((found) => setNavCount("waiting", found.counts.waiting), () => undefined);
      server.get<{ counts: { pending: number } }>(`/api/groups?lang=${langRef.current}`)
        .then((found) => setNavCount("groups", found.counts.pending), () => undefined);
    }
  }, [me, server, problem, setNavCount]);

  useEffect(() => {
    if (!meta || ready) return;
    setReady(true);
    applyRoute();
  }, [meta, ready, applyRoute]);

  useEffect(() => {
    if (!ready) return;
    const listen = () => applyRoute();
    window.addEventListener("popstate", listen);
    window.addEventListener("hashchange", listen);
    return () => {
      window.removeEventListener("popstate", listen);
      window.removeEventListener("hashchange", listen);
    };
  }, [ready, applyRoute]);

  useEffect(() => {
    if (!ready || !me?.permissions.includes("monitor.view")) return;   // the conversations' stream: theirs only
    const key = heldKey();
    const source = new EventSource(`/api/monitor/stream${key ? `?t=${encodeURIComponent(key)}` : ""}`);
    source.onopen = () => setConn({ kind: "live", message: "" });
    source.onerror = () => setConn((old) => ({ kind: "wait", message: old.message }));
    source.onmessage = (message: MessageEvent<string>) => {
      let ev: StreamEvent;
      try {
        ev = JSON.parse(message.data) as StreamEvent;
      } catch {
        return;
      }
      if (ev.type === "item") {
        const r = routeRef.current;
        dispatch({ type: "stream", item: ev.item, onLive: r.view === "live", filters: r.filters,
          atTop: (scroller.current?.scrollTop ?? 0) < AT_TOP });
        statsSoon();
        if (r.item === ev.item.id) setItemChanged((n) => n + 1);
      } else if (ev.type === "live") {
        if (ev.now && !Number.isNaN(Date.parse(ev.now))) skew.current = Date.parse(ev.now) - Date.now();
        const byQuestion = new Map<number, Live>();
        const background: Live[] = [];
        for (const l of ev.live || []) {
          if (l.message) byQuestion.set(l.message, l);
          else background.push(l);
        }
        setLive({ byQuestion, background, all: (ev.live || []).length });
        const open = routeRef.current.item;
        if (open && byQuestion.has(open)) setItemChanged((n) => n + 1);
      } else if (ev.type === "problem") {
        setConn({ kind: "bad", message: ev.message });
      } else if (ev.type === "ok") {
        setConn({ kind: "live", message: "" });
        void loadStats();
        if (routeRef.current.view === "live" && !feedRef.current.loaded && feedRef.current.failed) void loadPage(true);
      }
    };
    return () => source.close();
  }, [ready, me, statsSoon, loadStats, loadPage]);

  useEffect(() => {                                        // the KPIs every minute while the page is in view
    if (!ready) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void loadStats();
    }, STATS_EVERY);
    const back = () => {
      if (document.visibilityState === "visible") void loadStats();
    };
    document.addEventListener("visibilitychange", back);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", back);
    };
  }, [ready, loadStats]);

  /* ---------------------------------------------------------------- language, title, keyboard, tooltip, drawer */
  const switchLang = useCallback(() => {
    const next: Lang = lang === "uz" ? "en" : "uz";
    saveLang(next);
    setLang(next);
  }, [lang]);

  const { dept: shownDept, agent: shownAgent } = route.filters;
  useEffect(() => {
    document.documentElement.lang = lang;
    const page = route.view !== "live" ? "" : shownAgent ? f.agentName(shownAgent) : shownDept ? f.deptById(shownDept).name : "";
    document.title = meta ? `${meta.company} — ${page || viewName(t, route.view)}` : "City Pharm — monitor";
  }, [lang, meta, route.view, shownDept, shownAgent, f, t]);

  const searchBox = useRef<HTMLInputElement>(null);
  const keys = useRef({ modal, menuOpen, navOpen, route, feed });
  keys.current = { modal, menuOpen, navOpen, route, feed };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const now = keys.current;
      const active = document.activeElement;
      const typing = Boolean(active && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName));
      if (e.key === "Escape") {
        if (now.modal) setModal(null);
        else if (now.menuOpen) setMenuOpen(false);
        else if (now.navOpen) setNavOpen(false);
        else if (now.route.item) closeItem();
        return;
      }
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
      const j = e.key === "j" || e.key === "J" || e.code === "KeyJ";      // the same key on a Cyrillic layout
      const k = e.key === "k" || e.key === "K" || e.code === "KeyK";
      if (e.key === "/") {
        e.preventDefault();
        searchBox.current?.focus();
      } else if ((j || e.key === "ArrowDown") && now.route.view === "live" && now.route.item) {
        e.preventDefault();
        void step(1);
      } else if ((k || e.key === "ArrowUp") && now.route.view === "live" && now.route.item) {
        e.preventDefault();
        void step(-1);
      } else if (j && now.route.view === "live") {
        const first = shownIds(now.feed)[0];
        if (first) openItem(first, true);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [closeItem, openItem, step]);

  const tip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const move = (e: MouseEvent) => {
      const box = tip.current;
      if (!box) return;
      const el = (e.target as Element | null)?.closest?.("[data-tip]") as HTMLElement | null;
      if (!el) {
        box.hidden = true;
        return;
      }
      box.textContent = el.dataset.tip ?? "";
      box.hidden = false;
      box.style.left = `${e.clientX}px`;
      box.style.top = `${e.clientY}px`;
    };
    document.addEventListener("mousemove", move);
    return () => document.removeEventListener("mousemove", move);
  }, []);

  useEffect(() => {                                        // the drawer is only for narrow windows
    if (typeof window.matchMedia !== "function") return;
    const wide = window.matchMedia("(min-width: 961px)");
    const changed = () => {
      if (wide.matches) setNavOpen(false);
    };
    wide.addEventListener("change", changed);
    return () => wide.removeEventListener("change", changed);
  }, []);

  /* ---------------------------------------------------------------- what every view shares */
  const value = useMemo<Monitor>(() => ({
    lang, t, f, meta, me, can, now, route, visits, filter, clearFilter, setRange,
    openItem, closeItem, step: (dir) => void step(dir), itemChanged,
    server, toast, problem, openModal, closeModal,
    stats, loadStats: () => void loadStats(), live: live.byQuestion, background: live.background, setNavCount,
    feed, loadMore, revealPending, mergeCard, scroller,
  }), [lang, t, f, meta, me, can, now, route, visits, filter, clearFilter, setRange, openItem, closeItem, step,
    itemChanged, server, toast, problem, openModal, closeModal, stats, loadStats, live, setNavCount, feed, loadMore,
    revealPending, mergeCard]);

  const shown = shownProblem(problems, route.view);
  const operator = me?.realm === "operator";
  return (
    <MonitorContext.Provider value={value}>
      <div className={["app", route.item ? "with-detail" : "", navOpen ? "nav-open" : "", navHidden ? "nav-hidden" : ""].filter(Boolean).join(" ")} id="app">
        <Nav working={live.all} waiting={navCounts.waiting} groups={navCounts.groups} conn={navCounts.conn} lang={lang}
             onLang={switchLang} menuOpen={menuOpen} setMenuOpen={setMenuOpen} />
        <div className="scrim" id="scrim" onClick={() => (navOpen ? setNavOpen(false) : closeItem())} />
        <main className="main">
          <TopBar conn={conn} onBurger={burger} searchBox={searchBox} ready={ready} />
          <div className="scroll" id="scroll" ref={scroller}>
            <div className="wrap">
              {operator && (
                <div className="setup-banner" id="bootstrap">
                  <Icon name="shield" className="i lg" />
                  <div><b>{t.bootstrapTitle}</b>{t.bootstrapText}</div>
                </div>
              )}
              <div id="problem">
                {shown && (
                  <div className="banner bad" role="alert">
                    <Icon name="alert" className="i lg" />
                    <div><b>{t.problemTitle}</b>{shown.text}</div>
                  </div>
                )}
              </div>
              {VIEWS.map((view) => {
                const View = VIEW_COMPONENTS[view];
                const active = ready && route.view === view;
                const mounted = view === "live" || shownViews.has(view);
                return (
                  <section key={view} id={`view-${view}`} data-view={view} hidden={!(active || (!ready && view === "live"))}>
                    {mounted && (
                      <ViewBoundary visit={visits[view]} title={t.problemTitle}>
                        <View active={active} visit={visits[view]} />
                      </ViewBoundary>
                    )}
                  </section>
                );
              })}
            </div>
          </div>
        </main>
        <DetailPanel />
      </div>
      <DrillHost />
      <div className={toastState.on ? "toast on" : "toast"} id="toast" role="status">{toastState.text}</div>
      <div className="tip" id="tip" ref={tip} hidden />
      {modal && createPortal(
        <ModalFrame key={modal.key} wide={modal.wide} sheet={modal.sheet} onClose={closeModal}>{modal.content}</ModalFrame>,
        document.body,
      )}
    </MonitorContext.Provider>
  );
}

/** The banner to show on this view: its own problem, or one that concerns every view (the KPIs, the company). */
function shownProblem(problems: Record<string, Problem>, view: View): Problem | null {
  const list = Object.values(problems).filter((p) => p.source === view || p.source === "stats" || p.source === "meta");
  return list.sort((a, b) => b.at - a.at)[0] ?? null;
}
