// OWNER: Agent 01 (contract). One formatting convention for the whole product — Uzbek (Latin) defaults:
// dates dd.MM.yyyy, 24-hour time, numbers grouped with spaces and a comma decimal (uz-UZ), money in so'm.
// Underlying values are never changed here: ISO strings in, display strings out.
import { format, parseISO } from "date-fns";
import { uz as uzLocale } from "date-fns/locale";
import { currencyUnit, currentBrand } from "@/lib/brand";
import { useLocaleStore } from "@/i18n";

/** date-fns locale for calendars, month names and weekday names ("Noyabr", "Dushanba", "Du"). */
export const dateFnsLocale = uzLocale;

const toDate = (value: string | Date) => (typeof value === "string" ? parseISO(value) : value);

/** 09.11.2026 */
/** An empty value (a field the viewer may not see, a date not entered yet) is a dash, never a thrown error. */
export const formatDate = (value: string | Date | null | undefined) => (value ? format(toDate(value), "dd.MM.yyyy") : "—");
/** 9 noyabr 2026 */
export const formatDateLong = (value: string | Date) => format(toDate(value), "d MMMM yyyy", { locale: uzLocale }).toLowerCase().replace(/^(\d+ )(\p{L})/u, (_, d: string, c: string) => d + c);
/** Dushanba, 9 noyabr 2026 */
export const formatDateFull = (value: string | Date) => {
  const d = toDate(value);
  return `${format(d, "EEEE", { locale: uzLocale })}, ${formatDateLong(d)}`;
};
/** 09.11.2026 – 12.11.2026 */
export const formatDateRange = (from: string | Date, to: string | Date) => `${formatDate(from)} – ${formatDate(to)}`;
/** 08:00 (24-hour) */
export const formatTime = (value: string | Date) => format(toDate(value), "HH:mm");
/** 09.11.2026 08:00 */
export const formatDateTime = (value: string | Date) => `${formatDate(value)} ${formatTime(value)}`;
/** Noyabr 2026 */
export const formatMonthYear = (value: string | Date) => format(toDate(value), "LLLL yyyy", { locale: uzLocale });
/** Noy — short month for chart axes */
export const formatMonthShort = (value: string | Date) => format(toDate(value), "LLL", { locale: uzLocale });
/** Du / Se / Ch … — two-letter weekday for calendars */
export const formatWeekdayShort = (value: string | Date) => format(toDate(value), "EEEEEE", { locale: uzLocale });

// Chrome's bundled ICU has no `uz` locale data (Intl.NumberFormat("uz-UZ") silently falls back to en-US in the
// browser), so number formatting is explicit: thousands grouped with a non-breaking space, comma decimal.
const GROUP = "\u00a0";
const groupInteger = (digits: string) => digits.replace(/\B(?=(\d{3})+(?!\d))/g, GROUP);

function formatFixed(value: number, maxFractionDigits: number, minFractionDigits = 0): string {
  if (!Number.isFinite(value)) return "—";
  const negative = value < 0;
  const fixed = Math.abs(value).toFixed(maxFractionDigits);
  let [integer = "0", fraction = ""] = fixed.split(".");
  fraction = fraction.replace(/0+$/, "");
  while (fraction.length < minFractionDigits) fraction += "0";
  const body = groupInteger(integer) + (fraction ? `,${fraction}` : "");
  return negative ? `−${body}` : body;
}

/** 1 234 567,5 — Uzbek convention: space grouping, comma decimal (max 2 decimals). */
export const formatNumber = (value: number) => formatFixed(value, 2);
/** 1 234 567 */
export const formatInteger = (value: number) => formatFixed(Math.round(value), 0);
/** 25,5% */
export const formatPercent = (value: number, fractionDigits = 1) => `${formatFixed(value, fractionDigits)}%`;

/**
 * Money for display. The default currency is the company's (its brand: src/lib/brand.ts). UZS is whole so'm with
 * the word ("1 250 000 soʻm" / "сум"; tiyin is not shown); other ISO codes: "1 250,50 USD" (same grouping, code
 * suffix) — no reliance on browser ICU locale data.
 */
export const formatMoney = (amount: number, currency: string = currentBrand().currency) => {
  if (currency === "UZS") return `${formatInteger(amount)} ${currencyUnit(useLocaleStore.getState().locale, currency)}`;
  return `${formatFixed(amount, 2, amount % 1 === 0 ? 0 : 2)} ${currency}`;
};

/** "5 ta" — counter with the Uzbek classifier. */
export const formatCount = (value: number) => `${formatInteger(value)} ta`;

export const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
