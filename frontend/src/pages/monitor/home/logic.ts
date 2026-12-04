/* How the business page writes its numbers: the source's amounts, each currency apart, never converted. */
import type { Lang } from "../../../lib/i18n";
import type { Compare } from "./types";

function grouped(n: number, decimals: number): string {
  const fixed = Math.abs(n).toFixed(decimals);
  const [whole, part] = fixed.split(".");
  const spaced = whole.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  return `${n < 0 ? "−" : ""}${spaced}${part ? `.${part}` : ""}`;
}

/** "18 450 000 so'm", "$1 240", "$12.50", "3 EUR"; a count without a currency: "7". */
export function formatAmount(n: number, currency: string | null, _lang: Lang): string {
  const decimals = Number.isInteger(n) ? 0 : 2;
  if (!currency) return grouped(n, Number.isInteger(n) ? 0 : 1);
  if (currency === "UZS") return `${grouped(n, 0)} so'm`;
  if (currency === "USD") return `$${grouped(n, decimals)}`;
  return `${grouped(n, decimals)} ${currency}`;
}

/** The arrow of a comparison: which way, and whether that is the good way (grey when there is nothing to compare). */
export function arrow(c: Compare): { symbol: "▲" | "▼" | "–" | ""; tone: "good" | "bad" | "none" } {
  if (c.state === "none") return { symbol: "", tone: "none" };
  if (c.state === "flat") return { symbol: "–", tone: "none" };
  return { symbol: c.state === "up" ? "▲" : "▼", tone: c.good === null ? "none" : c.good ? "good" : "bad" };
}
