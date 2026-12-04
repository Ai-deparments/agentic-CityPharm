/* What every part of the monitor shares (MonitorPage provides it): the language and its texts, the company (meta),
   who is signed in, the route and the ways to change it, the server, the toast, the problem banner, dialogs, the
   KPIs, the work in progress and the Live view's questions. A view reads it with useMonitor(). */
import { createContext, useContext, type ReactNode, type RefObject } from "react";
import type { Me } from "../../lib/api";
import type { Lang } from "../../lib/i18n";
import type { FeedState } from "./feed";
import type { Format } from "./format";
import type { FilterKey, Range, Route, View } from "./route";
import type { MonitorTexts } from "./texts";
import type { Card, Live, Meta, Permission, Stats } from "./types";

export interface Server {
  /** GET; a 401 sends the person to sign in; `lang` asks for refusals in the page's language. */
  get<T>(path: string, lang?: Lang): Promise<T>;
  /** POST JSON with the session's CSRF value. */
  post<T>(path: string, body: unknown, lang?: Lang): Promise<T>;
  /** POST a file's bytes as the body (`path` carries its query). */
  upload<T>(path: string, file: Blob): Promise<T>;
}

export interface Monitor {
  lang: Lang;
  t: MonitorTexts;
  f: Format;
  meta: Meta | null;
  me: Me | null;
  can(permission: Permission): boolean;
  /** The server's clock, in ms (the browser's may be wrong). */
  now(): number;

  route: Route;
  /** Each view's visits: a view (re)loads what it shows when it becomes active and whenever its number changes (a new
   *  route for it: other filters, another range, the same view again from the nav). */
  visits: Record<View, number>;
  /** A filter clicked anywhere: shows Live with it (a status clicked again is taken off). */
  filter(key: FilterKey, value: string | number, label?: string): void;
  clearFilter(key: FilterKey): void;
  setRange(range: Range): void;
  /** The question in the detail panel (`push`: a history entry, so Back closes it). */
  openItem(id: number, push: boolean): void;
  closeItem(): void;
  /** The next (1) or previous (-1) question of the Live list. */
  step(dir: 1 | -1): void;
  /** Increments when the open question changed on the server (the detail panel reads it again, at most every 900 ms). */
  itemChanged: number;

  server: Server;
  toast(text: string): void;
  /** The banner under the bar: `source` is a view or "stats"/"meta"; null takes that source's banner off. A view's
   *  banner shows while that view is open; "stats" and "meta" show on every view. */
  problem(source: string, err: unknown): void;
  /** A dialog over the page; `wide` for a large form, `sheet` for one that rises from the bottom (Add a bot). */
  openModal(content: ReactNode, opts?: { wide?: boolean; sheet?: boolean }): void;
  closeModal(): void;

  stats: Stats | null;
  loadStats(): void;
  /** Work in progress on questions (by question id) and without one (schedules, follow-ups). */
  live: Map<number, Live>;
  background: Live[];
  /** The counts in the nav that views know (Connections: systems that need keys; Bot users: people waiting; Groups:
   *  groups waiting for approval). */
  setNavCount(which: NavCount, n: number): void;

  feed: FeedState;
  /** The next page of the Live list (nothing while one is loading, or when all are there). */
  loadMore(): void;
  /** The "N new" questions into the list (and the list back to its top). */
  revealPending(): void;
  /** What the detail panel read of a question, onto its card (feed.pick: status, answer, cost, sources…). */
  mergeCard(id: number, fields: Partial<Card>): void;
  /** The panes' scroller (#scroll): the Live view watches it for paging and new questions. */
  scroller: RefObject<HTMLDivElement | null>;
}

/** The nav's counts a view can set. */
export type NavCount = "conn" | "waiting" | "groups";

/** What MonitorPage gives each view. */
export interface ViewProps {
  /** The view is the one shown (the others stay, hidden, and keep what they hold). */
  active: boolean;
  /** Changes on every visit that should load the view's data again (Monitor.visits). */
  visit: number;
}

export const MonitorContext = createContext<Monitor | null>(null);

export function useMonitor(): Monitor {
  const found = useContext(MonitorContext);
  if (!found) throw new Error("useMonitor outside MonitorPage");
  return found;
}
