// The events under the picture: always newest first, by the time each happened — whether it came with the snapshot
// (the server sends it newest first too) or just now through the live stream, which can arrive out of order.
import type { FeedRow } from "../../api/live-api";

export const FEED_MAX = 20;

const when = (row: FeedRow) => {
  const t = row.at ? Date.parse(row.at) : NaN;
  return Number.isNaN(t) ? -Infinity : t;
};

/** The rows sorted newest first (ties keep their order), at most `max`. */
export function newestFirst(rows: FeedRow[], max = FEED_MAX): FeedRow[] {
  return rows.map((row, i) => ({ row, i, t: when(row) }))
    .sort((a, b) => b.t - a.t || a.i - b.i)
    .slice(0, max)
    .map((x) => x.row);
}

/** The snapshot's rows with the live ones that happened after it was taken (the rest are in the snapshot already). */
export function mergeFeed(live: FeedRow[], snapshot: FeedRow[], takenAt: string, max = FEED_MAX): FeedRow[] {
  const since = Date.parse(takenAt);
  const fresh = Number.isNaN(since) ? [] : live.filter((row) => when(row) > since);
  return newestFirst([...fresh, ...snapshot], max);
}
