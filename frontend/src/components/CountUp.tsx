/* A number that counts up to itself (docs/design.md → Motion): the first number in a text ("2 596", "2.23 bn", "861
   K", "75%") grows from 0 (or from what it showed before) to its value, keeping how it is written (groups, decimals,
   what comes before and after). Not for those who asked their system for less motion, nor where the browser cannot
   tell (a test): there the text is shown as it is. */
import { useLayoutEffect, useRef, useState } from "react";

const NUM = /^(\D*?)(\d(?:[\d\s\u00a0\u202f]*\d)?(?:[.,]\d+)?)(.*)$/s;      // the number ends on a digit
const GROUP = /[\s\u00a0\u202f]/;

function still(): boolean {
  return typeof window === "undefined" || typeof window.matchMedia !== "function"
    || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function CountUp({ text, duration = 900 }: { text: string; duration?: number }) {
  const m = text.match(NUM);
  const target = m ? parseFloat(m[2].replace(/[\s\u00a0\u202f]/g, "").replace(",", ".")) : NaN;
  const [shown, setShown] = useState<number | null>(null);
  const prev = useRef(0);

  useLayoutEffect(() => {
    if (!Number.isFinite(target) || still() || prev.current === target) {
      prev.current = Number.isFinite(target) ? target : 0;
      setShown(null);
      return undefined;
    }
    const from = prev.current;
    const t0 = performance.now();
    let frame = 0;
    setShown(from);
    const tick = (t: number) => {
      const p = Math.min(1, (t - t0) / duration);
      setShown(from + (target - from) * (p === 1 ? 1 : 1 - 2 ** (-10 * p)));      // ease out
      if (p < 1) frame = requestAnimationFrame(tick);
      else {
        prev.current = target;
        setShown(null);
      }
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      prev.current = target;
    };
  }, [target, duration]);

  if (!m || shown === null) return <>{text}</>;
  const raw = m[2];
  const decimals = (raw.split(/[.,]/)[1] || "").length;
  const dot = raw.match(/[.,]/)?.[0] || ".";
  const sep = raw.match(GROUP)?.[0];
  const [whole, part] = shown.toFixed(decimals).split(".");
  const grouped = sep ? whole.replace(/\B(?=(\d{3})+(?!\d))/g, sep) : whole;
  return <>{`${m[1]}${grouped}${part ? dot + part : ""}${m[3]}`}</>;          // one text node, as when it is still
}
