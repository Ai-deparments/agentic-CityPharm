/* What a view of the range shows (People, Insights, Costs: GET <path>?range=…), loaded as the old page's loadPeople and
   loadInsights did (monitor.js showView: `reload || first || !state.peopleData`): on every visit while the view is
   shown, and on any other new route of the shown view (the nav link again, Back or Forward over `?item=`) while nothing
   of this range is held (the first load or the last one failed) and no request is out; the skeleton only when nothing
   of this range is held yet (the first visit, another range — however the range changed), otherwise what is shown
   stays until the new answer replaces it; a failure empties the view and keeps nothing on screen until a load
   succeeds again (the old page brought the stale answer back on a language switch, and did not ask again on a new
   route while it held that stale answer). A 503 explains itself in the banner, and so does a 500 (the old page left
   the view blank without a word; the Live view always explained both); a refusal or an unreachable server leaves the
   view empty, as before. An answer that comes after a newer request was sent is dropped (the old page let it
   overwrite the newer one). */
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../../lib/api";
import { useMonitor } from "../context";
import type { Range, Route } from "../route";

export interface RangeData<T> {
  /** The last answer (null: nothing of this range yet — the skeleton). */
  data: T | null;
  /** The last load failed: the view shows nothing. */
  failed: boolean;
}

interface Held<T> extends RangeData<T> {
  range: Range | null;
}

export function useRangeData<T>(source: "people" | "insights" | "costs", path: string, active: boolean, visit: number): RangeData<T> {
  const { server, route, problem } = useMonitor();
  const [held, setHeld] = useState<Held<T>>({ data: null, range: null, failed: false });
  const loaded = useRef<number | null>(null);         // the visit last loaded (a visit loads once)
  const seen = useRef<Route | null>(null);            // the route last seen while shown
  const out = useRef(false);                          // the last request has not been answered yet
  const seq = useRef(0);
  const range = route.range;

  useEffect(() => {
    if (!active) return;
    const newVisit = loaded.current !== visit;
    const newRoute = seen.current !== route;
    loaded.current = visit;
    seen.current = route;
    const missing = held.failed || held.data === null || held.range !== range;
    if (!newVisit && !(newRoute && missing && !out.current)) return;
    const mine = ++seq.current;
    out.current = true;
    setHeld((old) => (old.range === range && old.data ? old : { data: null, range, failed: false }));
    server.get<T>(`${path}?range=${range}`).then((found) => {
      if (mine !== seq.current) return;
      out.current = false;
      setHeld({ data: found, range, failed: false });
      problem(source, null);
    }, (err: unknown) => {
      if (mine !== seq.current) return;
      out.current = false;
      setHeld((old) => ({ ...old, failed: true }));
      if (err instanceof ApiError && (err.status === 503 || err.status === 500)) problem(source, err);
    });
  }, [active, visit, route, range, held, server, problem, path, source]);

  return { data: held.failed ? null : held.data, failed: held.failed };
}
