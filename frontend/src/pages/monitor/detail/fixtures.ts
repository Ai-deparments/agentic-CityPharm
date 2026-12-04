/* What the detail panel's tests share: a question in full as the server sends it, moments after it was asked, the
   server's answers by question id, the Live list's pages, requests held back (to see the skeleton, or an answer
   arriving late), and the panel's parts. */
import { act } from "@testing-library/react";
import { vi } from "vitest";
import { card, META } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import type { Card } from "../types";
import type { DetailItem, DetailRun } from "./types";

export const ASKED = Date.parse("2026-10-08T08:30:00+00:00");

/** The moment `seconds` after the question was asked, as the server writes it (no fraction when there is none). */
export function T(seconds: number): string {
  return new Date(ASKED + seconds * 1000).toISOString().replace(".000Z", "+00:00").replace("Z", "+00:00");
}

export function run(id: number, more: Partial<DetailRun> = {}): DetailRun {
  return { id, parent: null, agent: "leadership.coo", kind: "question", status: "done", task: null, started: T(1),
    finished: T(5), steps: 2, input_tokens: 100, output_tokens: 20, cost: 0.012, error: null, ...more };
}

/** A question in full: card(id)'s fields (answered by Zarina in 5 s), one answer, one run, nothing else. */
export function detail(id: number, more: Partial<DetailItem> = {}): DetailItem {
  return {
    ...card(id),
    answers: [{ id: id * 100, at: T(5), text: `Answer ${id}`, status: "sent", error: null, media: null }],
    conversation: 42,
    identities: [],
    runs: [run(id * 10)],
    events: [],
    models: [],
    approval_list: [],
    ...more,
  };
}

export const idOf = (call: Call) => Number(new URL(call.url, "http://test").searchParams.get("id"));

/** GET /api/monitor/item answered from a list (a function: what it holds when asked), else 404 as the server does. */
export function items(list: DetailItem[] | (() => DetailItem[])): Routes[string] {
  return (call) => {
    const found = (typeof list === "function" ? list() : list).find((x) => x.id === idOf(call));
    return found ? { body: found } : { status: 404, body: { error: "no such question" } };
  };
}

export const itemCalls = (calls: Call[]) => calls.filter((c) => c.path === "/api/monitor/item");
export const contextCalls = (calls: Call[]) => calls.filter((c) => c.path === "/api/monitor/context");
export const feedCalls = (calls: Call[]) => calls.filter((c) => c.path === "/api/monitor/feed");

/** GET /api/monitor/feed in pages: the first, then the one after the last question of the one before (?before=). */
export function pages(...list: Card[][]): Routes[string] {
  return (call) => {
    const before = Number(new URL(call.url, "http://test").searchParams.get("before")) || null;
    const at = before === null ? 0 : list.findIndex((_, i) => i > 0 && list[i - 1][list[i - 1].length - 1].id === before);
    const page = at >= 0 ? list[at] : [];
    const next = at >= 0 && at < list.length - 1 ? page[page.length - 1].id : null;
    return { body: { items: page, next, now: META.now } };
  };
}

/** The end of the Live list far below the window (jsdom puts every box at 0, so the Live view would see its end and
 *  read the next page by itself): a next page comes only when a test asks for it. */
export function farEnd() {
  return vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const [top, bottom] = this.id === "scroll" ? [0, 800] : this.id === "sentinel" ? [6000, 6001] : [0, 0];
    return { top, bottom, left: 0, right: 0, width: 0, height: bottom - top, x: 0, y: top, toJSON: () => ({}) } as DOMRect;
  });
}

/** Holds the requests whose address starts with `prefix` until the returned function lets them through. */
export function hold(prefix: string): () => Promise<void> {
  const mocked = vi.mocked(fetch);
  const real = mocked.getMockImplementation()!;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  mocked.mockImplementation(async (input, init) => {
    if (String(input).startsWith(prefix)) await gate;
    return real(input, init);
  });
  return () => act(async () => {
    release();
  });
}

/** The browser goes to an address (a link, Back): the page follows it. */
export function go(hash: string): void {
  act(() => {
    window.history.pushState(null, "", `/${hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}

/** Lets time pass for real (the panel's 900 ms between two readings). */
export function wait(ms: number): Promise<void> {
  return act(() => new Promise<void>((resolve) => {
    window.setTimeout(resolve, ms);
  }));
}

export const aside = () => document.getElementById("detail")!;
export const body = () => document.getElementById("detail-body")!;
export const acc = (key: string) => body().querySelector<HTMLDetailsElement>(`details.acc[data-key="${key}"]`);
export const rows = () => [...body().querySelectorAll<HTMLLIElement>(".tl > li")];
export const toastText = () => document.getElementById("toast")!.textContent;
