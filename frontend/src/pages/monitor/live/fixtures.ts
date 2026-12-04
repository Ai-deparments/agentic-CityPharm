/* What the Live view's tests share: moments before the server's "now", a feed served page by page, work in
   progress, a feed request held back (to see the list loading), and a scroller whose position a test sets. */
import { act } from "@testing-library/react";
import { vi } from "vitest";
import { META } from "../../../test/monitor";
import type { Call } from "../../../test/server";
import type { Card, Live } from "../types";

export const NOW = Date.parse(META.now);

/** The moment `seconds` before the server's now, as the server writes it. */
export function ago(seconds: number): string {
  return new Date(NOW - seconds * 1000).toISOString();
}

/** A feed answered page by page: the first page without `before`, the next one after the last id of the one
 *  before it; `next` is that last id while more pages follow. */
export function pages(...list: Card[][]) {
  return (call: Call) => {
    const before = new URL(call.url, "http://test").searchParams.get("before");
    const at = before ? list.findIndex((_, i) => i > 0 && list[i - 1][list[i - 1].length - 1].id === Number(before)) : 0;
    const page = at >= 0 ? list[at] : [];
    const next = at >= 0 && at < list.length - 1 ? page[page.length - 1].id : null;
    return { body: { items: page, next, now: META.now } };
  };
}

/** Work in progress as the stream sends it. */
export function work(run: number, more: Partial<Live> = {}): Live {
  return { run, message: null, kind: "question", agent: "hr.hr", started: ago(5),
    doing: { agent: "hr.hr", what: "thinking" }, steps: [], ...more };
}

export const feedCalls = (calls: Call[]) => calls.filter((c) => c.path === "/api/monitor/feed");
export const statsCalls = (calls: Call[]) => calls.filter((c) => c.path === "/api/monitor/stats");

export function cardEl(id: number): HTMLElement | null {
  return document.querySelector<HTMLElement>(`#feed .card[data-id="${id}"]`);
}

export function kpiTiles(): HTMLElement[] {
  return [...document.querySelectorAll<HTMLElement>("#kpis > .kpi")];
}

/** Holds every request to `path` from now on until the returned function lets them through. */
export function holdPath(path: string): () => Promise<void> {
  const mocked = vi.mocked(fetch);
  const real = mocked.getMockImplementation()!;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  mocked.mockImplementation(async (input, init) => {
    if (String(input).startsWith(path)) await gate;
    return real(input, init);
  });
  return () => act(async () => {
    release();
  });
}

/** Holds every feed request from now on until the returned function lets them through. */
export function holdFeed(): () => Promise<void> {
  return holdPath("/api/monitor/feed");
}

/** The panes' scroller at a position a test chooses (jsdom has no layout); scrollTo moves it. */
export function scroller(top: number) {
  const box = document.getElementById("scroll")!;
  let at = top;
  Object.defineProperty(box, "scrollTop", { configurable: true, get: () => at, set: (v: number) => { at = v; } });
  const to = vi.fn((opts?: ScrollToOptions) => {
    at = opts?.top ?? at;
  });
  box.scrollTo = to as unknown as typeof box.scrollTo;
  return { box, to, at: (v: number) => { at = v; } };
}

/** Where things are on the screen (jsdom has no layout): the sentinel `ahead` px below the scroller's bottom. */
export function layout(ahead: { value: number }) {
  return vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const rect = (top: number, bottom: number) => ({ top, bottom, left: 0, right: 0, width: 0, height: bottom - top, x: 0, y: top,
      toJSON: () => ({}) }) as DOMRect;
    if (this.id === "scroll") return rect(0, 800);
    if (this.id === "sentinel") return rect(800 + ahead.value, 801 + ahead.value);
    return rect(0, 0);
  });
}
