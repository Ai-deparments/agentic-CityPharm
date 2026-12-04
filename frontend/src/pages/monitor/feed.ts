/* The questions on the Live view, as one state changed by plain events: a page from the server, a question from the
   stream, the "N new" pill, a card fading out. Pure, so the page, the stream and the tests share the same rules —
   the old page's (monitor.js loadFeed, upsert, insertTop, removeCard), with three of its gaps closed: a question that
   arrives while the first page loads waits for it (it used to land above it, out of order), "Today" and "Yesterday"
   are worked out when shown (they used to stay as written past midnight), and a page that failed is not asked for
   again on every scroll. */
import type { Filters } from "./route";
import type { Card } from "./types";

export interface FeedState {
  epoch: number;                 // a new list (other filters): answers for an older one are dropped
  items: Map<number, Card>;
  order: number[];               // newest first
  next: number | null;           // where the next page starts
  loading: boolean;
  done: boolean;
  loaded: boolean;               // the list's first page has arrived
  failed: boolean;               // the last page did not arrive (a scroll does not ask again at once)
  early: Card[];                 // questions from the stream before the first page arrived
  pending: Card[];               // newer questions waiting behind the "N new" pill (the person scrolled down)
  fresh: Set<number>;            // inserted live: they arrive with a short animation
  gone: Set<number>;             // no longer match the filters: they fade out, then go
}

export type FeedAction =
  | { type: "reset"; epoch: number }
  | { type: "request"; epoch: number }
  | { type: "page"; epoch: number; items: Card[]; next: number | null }
  | { type: "failed"; epoch: number }
  | { type: "stream"; item: Card; onLive: boolean; atTop: boolean; filters: Filters }
  | { type: "reveal" }
  | { type: "drop"; id: number }
  | { type: "merge"; id: number; fields: Partial<Card> };

export const EMPTY_FEED: FeedState = {
  epoch: 0, items: new Map(), order: [], next: null, loading: false, done: false, loaded: false, failed: false,
  early: [], pending: [], fresh: new Set(), gone: new Set(),
};

/** Whether a question belongs in the list the filters show (a text search: only the server can tell). */
export function matches(item: Card, f: Filters): boolean {
  if (f.q) return false;
  if (f.status === "flagged" && !item.flag) return false;
  if (f.status && f.status !== "flagged" && item.status !== f.status) return false;
  if (f.person && String(item.person.id) !== f.person) return false;
  if (f.front && item.front !== f.front) return false;
  if (f.agent && item.agent !== f.agent) return false;
  if (f.dept && String(item.agent).split(".")[0] !== f.dept) return false;
  return true;
}

/** The questions shown, newest first (not those fading out). */
export function shownIds(state: FeedState): number[] {
  return state.order.filter((id) => !state.gone.has(id));
}

function insertTop(state: FeedState, cards: Card[], fresh: boolean): FeedState {
  const items = new Map(state.items);
  const order = [...state.order];
  const added = new Set(state.fresh);
  for (const card of [...cards].sort((a, b) => a.id - b.id)) {
    if (items.has(card.id)) continue;
    items.set(card.id, card);
    order.unshift(card.id);
    if (fresh) added.add(card.id);
  }
  return { ...state, items, order, fresh: added };
}

export function feedReducer(state: FeedState, action: FeedAction): FeedState {
  switch (action.type) {
    case "reset":
      return { ...EMPTY_FEED, epoch: action.epoch, items: new Map(), fresh: new Set(), gone: new Set() };
    case "request":
      return action.epoch === state.epoch ? { ...state, loading: true, failed: false } : state;
    case "failed":
      return action.epoch === state.epoch ? { ...state, loading: false, failed: true } : state;
    case "page": {
      if (action.epoch !== state.epoch) return state;
      const items = new Map(state.items);
      const order = [...state.order];
      for (const card of action.items) {
        if (items.has(card.id)) continue;
        items.set(card.id, card);
        order.push(card.id);
      }
      let next: FeedState = { ...state, items, order, next: action.next, done: !action.next, loading: false,
        loaded: true, failed: false, early: [] };
      if (!state.loaded && state.early.length) {             // what the stream brought meanwhile, if newer
        const newest = order[0] ?? 0;
        next = insertTop(next, state.early.filter((c) => c.id > newest), false);
        for (const card of state.early) {                    // and newer states of the questions on the page
          if (next.items.has(card.id) && card.id <= newest) next.items.set(card.id, card);
        }
      }
      return next;
    }
    case "stream": {
      const { item, filters } = action;
      if (state.items.has(item.id) && !state.gone.has(item.id)) {
        if (!matches(item, filters) && !filters.q) return { ...state, gone: new Set(state.gone).add(item.id) };
        const items = new Map(state.items).set(item.id, item);
        const fresh = new Set(state.fresh);
        fresh.delete(item.id);
        return { ...state, items, fresh };
      }
      if (!action.onLive || !matches(item, filters)) return state;
      if (!state.loaded) {
        const early = state.early.filter((c) => c.id !== item.id);
        return { ...state, early: [...early, item] };
      }
      const newest = shownIds(state)[0] ?? 0;
      if (item.id <= newest) return state;
      const queued = state.pending.findIndex((c) => c.id === item.id);
      if (queued >= 0) {
        const pending = [...state.pending];
        pending[queued] = item;
        return { ...state, pending };
      }
      if (action.atTop) return insertTop(state, [item], true);
      return { ...state, pending: [...state.pending, item] };
    }
    case "reveal":
      return state.pending.length ? { ...insertTop(state, state.pending, true), pending: [] } : state;
    case "drop": {
      if (!state.gone.has(action.id)) return state;
      const items = new Map(state.items);
      items.delete(action.id);
      const gone = new Set(state.gone);
      gone.delete(action.id);
      return { ...state, items, gone, order: state.order.filter((id) => id !== action.id) };
    }
    case "merge": {
      const card = state.items.get(action.id);
      if (!card) return state;
      return { ...state, items: new Map(state.items).set(action.id, { ...card, ...action.fields }) };
    }
  }
}

/** The fields of a question in full (the detail panel) that its card keeps too. */
export function pick(item: Partial<Card>): Partial<Card> {
  const out: Partial<Card> = {};
  for (const key of ["status", "error", "answer", "answered_at", "seconds", "run", "chain", "cost", "steps", "sources",
    "issues", "flag"] as const) {
    if (key in item) (out as Record<string, unknown>)[key] = item[key];
  }
  return out;
}
