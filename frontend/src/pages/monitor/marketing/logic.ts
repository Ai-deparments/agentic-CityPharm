/* What the Marketing pages share with the platform's Sales pages (sales/logic.ts where a company has them), brought
   here alone: how counts and sums are written, a day as "31.10", and loading a page's data (again on each visit and
   whenever its question changes). */
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../../lib/api";
import type { Lang } from "../../../lib/i18n";
import { useMonitor } from "../context";

function grouped(n: number, decimals = 0): string {
  const fixed = Math.abs(n).toFixed(decimals);
  const [whole, part] = fixed.split(".");
  return `${n < 0 ? "−" : ""}${whole.replace(/\B(?=(\d{3})+(?!\d))/g, " ")}${part ? `.${part}` : ""}`;
}

/** A count: "1 899". */
export function count(n: number): string {
  return grouped(n);
}

/** A sum in short, for tiles and bars: "2.23 bn" / "2,23 mlrd", "860.6 K" / "860,6 ming". */
export function short(n: number, lang: Lang): string {
  const units: [number, string, string][] = [[1e9, "bn", "mlrd"], [1e6, "M", "mln"], [1e3, "K", "ming"]];
  for (const [size, en, uz] of units) {
    if (Math.abs(n) >= size) {
      const v = n / size;
      const fixed = v.toFixed(Math.abs(v) >= 100 ? 0 : Math.abs(v) >= 10 ? 1 : 2);
      const text = fixed.includes(".") ? fixed.replace(/\.?0+$/, "") : fixed;     // 740 stays 740; 2.50 is 2.5
      return `${lang === "uz" ? text.replace(".", ",") : text} ${lang === "uz" ? uz : en}`;
    }
  }
  return grouped(Math.round(n));
}

/** "2026-10-31" → "31.10" (a day in a table or under a chart). */
export function dm(day: string | null): string {
  return day ? `${day.slice(8, 10)}.${day.slice(5, 7)}` : "";
}

/** What a page's read is at: its answer (the last one, kept while a newer one is on its way), whether a read is on
 *  its way, whether the last one failed and why, and asking again. */
export interface Loaded<T> {
  data: T | null;
  failed: boolean;
  loading: boolean;
  error: string;
  retry: () => void;
}

/** One page's data: loaded when the page is shown, on each visit, and whenever its query changes; what is shown stays
 *  until the new answer comes; an answer to an older question is dropped. `quiet`: the page shows the failure itself
 *  (its own error state with a retry), so the frame's banner is not raised as well. */
export function useSales<T>(view: string, path: string, q: string, active: boolean, visit: number, opts: { quiet?: boolean } = {}): Loaded<T> {
  const { server, problem, lang } = useMonitor();
  const [held, setHeld] = useState<{ data: T | null; failed: boolean; loading: boolean; error: string }>({ data: null, failed: false, loading: false, error: "" });
  const [again, setAgain] = useState(0);
  const seq = useRef(0);
  const quiet = Boolean(opts.quiet);
  useEffect(() => {
    if (!active) return;
    const mine = ++seq.current;
    setHeld((old) => (old.loading ? old : { ...old, loading: true }));
    server.get<T>(`${path}?${q}`, lang).then((found) => {
      if (mine !== seq.current) return;
      setHeld({ data: found, failed: false, loading: false, error: "" });
      if (!quiet) problem(view, null);
    }, (err: unknown) => {
      if (mine !== seq.current) return;
      setHeld((old) => ({ ...old, failed: true, loading: false, error: err instanceof Error ? err.message : String(err ?? "") }));
      if (!quiet && !(err instanceof ApiError && err.status === 401)) problem(view, err);
    });
  }, [view, path, q, active, visit, server, problem, lang, again, quiet]);
  const retry = useCallback(() => setAgain((n) => n + 1), []);
  return { ...held, retry };
}
