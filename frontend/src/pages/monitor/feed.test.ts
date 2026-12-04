import { describe, expect, it } from "vitest";
import { card } from "../../test/monitor";
import { EMPTY_FEED, feedReducer, matches, pick, shownIds, type FeedAction, type FeedState } from "./feed";
import { NO_FILTERS } from "./route";

const run = (actions: FeedAction[], from: FeedState = EMPTY_FEED) => actions.reduce(feedReducer, from);
const loaded = (ids: number[], next: number | null = null) =>
  run([{ type: "reset", epoch: 1 }, { type: "request", epoch: 1 }, { type: "page", epoch: 1, items: ids.map((id) => card(id)), next }]);
const stream = (id: number, more = {}, atTop = true, filters = NO_FILTERS): FeedAction =>
  ({ type: "stream", item: card(id, more), onLive: true, atTop, filters });

describe("the Live list", () => {
  it("adds pages below, without repeating a question, and knows when all are there", () => {
    let s = loaded([30, 29, 28], 28);
    expect(s.order).toEqual([30, 29, 28]);
    expect(s.done).toBe(false);
    s = run([{ type: "request", epoch: 1 }, { type: "page", epoch: 1, items: [card(28), card(27)], next: null }], s);
    expect(s.order).toEqual([30, 29, 28, 27]);
    expect(s.done).toBe(true);
  });

  it("drops an answer for an older list", () => {
    const s = run([{ type: "reset", epoch: 1 }, { type: "reset", epoch: 2 },
      { type: "page", epoch: 1, items: [card(5)], next: null }]);
    expect(s.order).toEqual([]);
    expect(s.loaded).toBe(false);
  });

  it("puts a new question on top, with its arrival, when the list is at its top", () => {
    const s = run([stream(31)], loaded([30, 29]));
    expect(s.order).toEqual([31, 30, 29]);
    expect(s.fresh.has(31)).toBe(true);
  });

  it("keeps new questions behind the 'N new' pill while the person reads further down, then shows them", () => {
    let s = run([stream(31, {}, false), stream(32, {}, false), stream(31, { status: "answered" }, false)], loaded([30]));
    expect(s.order).toEqual([30]);
    expect(s.pending.map((c) => c.id)).toEqual([31, 32]);
    s = feedReducer(s, { type: "reveal" });
    expect(s.order).toEqual([32, 31, 30]);
    expect(s.pending).toEqual([]);
  });

  it("ignores questions older than the newest shown, and any while a search is on", () => {
    expect(run([stream(29)], loaded([30])).order).toEqual([30]);
    const searching = { ...NO_FILTERS, q: "un" };
    expect(run([stream(31, {}, true, searching)], loaded([30])).order).toEqual([30]);
  });

  it("updates a shown question, and fades out one that no longer matches the filters", () => {
    const answering = { ...NO_FILTERS, status: "answering" };
    let s = loaded([30]);
    s = run([stream(30, { status: "answering", answer: null }, true, answering)], s);
    expect(s.items.get(30)?.status).toBe("answering");
    s = run([stream(30, { status: "answered" }, true, answering)], s);
    expect(s.gone.has(30)).toBe(true);
    expect(shownIds(s)).toEqual([]);
    s = feedReducer(s, { type: "drop", id: 30 });
    expect(s.order).toEqual([]);
    expect(s.items.has(30)).toBe(false);
  });

  it("holds questions that arrive before the first page, then adds the newer ones on top in order", () => {
    let s = run([{ type: "reset", epoch: 1 }, stream(100, { status: "answered" }), stream(131)]);
    expect(s.order).toEqual([]);
    s = feedReducer(s, { type: "page", epoch: 1, items: [card(130), card(100, { status: "answering" })], next: null });
    expect(s.order).toEqual([131, 130, 100]);
    expect(s.items.get(100)?.status).toBe("answered");
  });

  it("merges what the detail panel read into the card", () => {
    const s = feedReducer(loaded([30]), { type: "merge", id: 30, fields: pick({ ...card(30), cost: 1.5, question: "x" }) });
    expect(s.items.get(30)?.cost).toBe(1.5);
    expect(s.items.get(30)?.question).toBe("Question 30");
  });

  it("matches as the old page did", () => {
    const item = card(1, { status: "refused", flag: "asked an agent they may not ask", agent: "hr.hr" });
    expect(matches(item, { ...NO_FILTERS, status: "flagged" })).toBe(true);
    expect(matches(item, { ...NO_FILTERS, status: "refused", dept: "hr" })).toBe(true);
    expect(matches(item, { ...NO_FILTERS, person: "12" })).toBe(false);
    expect(matches(item, { ...NO_FILTERS, agent: "hr.hr", dept: "bi" })).toBe(false);
  });
});
