// Small helpers shared by the payroll v2 pages: money in minor units, months, localized labels and error toasts.
import { addMonths, format, parseISO } from "date-fns";
import { ru as ruLocale, uz as uzLocale } from "date-fns/locale";
import { toast } from "sonner";
import { hasMessage, t, useLocaleStore, type MessageKey } from "@/i18n";
import { HttpError } from "@/lib/http";
import { formatInteger } from "@/lib/format";
import type { Minor } from "../data/types-v2";

// ---------------------------------------------------------------- money
/** Whole so'm of a minor amount, grouped: 150000000 → "1 500 000" (negative with a minus sign). */
export const som = (minor: Minor | null | undefined) => (minor === null || minor === undefined ? "—" : formatInteger(minor / 100));

/** Same with the unit: "1 500 000 so'm". */
export const somUnit = (minor: Minor | null | undefined) => (minor === null || minor === undefined ? "—" : `${som(minor)} ${t("payrollV2.money.unit")}`);

/** Signed display for lines and effects: "+1 500 000" / "−250 000". */
export const somSigned = (minor: Minor | null | undefined) => {
  if (minor === null || minor === undefined) return "—";
  return minor > 0 ? `+${som(minor)}` : som(minor);
};

/** Text for a so'm input prefilled from a minor amount: 150000000 → "1 500 000" (plain spaces, so it parses back). */
export const somInput = (minor: Minor | null | undefined) =>
  minor === null || minor === undefined ? "" : String(Math.round(minor / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, " ");

/**
 * Parses what a person typed in so'm into an integer number of tiyin, without floating point:
 * digits with optional spaces as group separators (and a leading minus when `signed`). Anything else → null.
 */
export function parseSom(text: string, options: { signed?: boolean } = {}): Minor | null {
  const cleaned = text.replace(/[\s  ]/g, "").replace(/^[−–]/, "-");
  const pattern = options.signed ? /^-?\d+$/ : /^\d+$/;
  if (!pattern.test(cleaned)) return null;
  const negative = cleaned.startsWith("-");
  const digits = negative ? cleaned.slice(1) : cleaned;
  const whole = Number(digits);
  if (!Number.isSafeInteger(whole) || !Number.isSafeInteger(whole * 100)) return null;
  const minor = whole * 100;
  return negative ? -minor : minor;
}

/** "4,5" / "4.5" / "3" → "4.5" / "3"; anything that is not a non-negative decimal → null. */
export function parsePercent(text: string): string | null {
  const cleaned = text.trim().replace(",", ".");
  if (!/^\d+(\.\d+)?$/.test(cleaned)) return null;
  return cleaned;
}

/** Non-negative whole number typed in a field, else null. */
export function parseCount(text: string): number | null {
  const cleaned = text.trim();
  if (!/^\d+$/.test(cleaned)) return null;
  const value = Number(cleaned);
  return Number.isSafeInteger(value) ? value : null;
}

// ---------------------------------------------------------------- months and locale
const dateLocale = () => (useLocaleStore.getState().locale === "ru" ? ruLocale : uzLocale);

const capitalize = (text: string) => (text ? text.charAt(0).toUpperCase() + text.slice(1) : text);

/** "2026-11-01", "2026-11" or "2026-11-01..2026-11-30" → "Noyabr 2026" in the current UI language. */
export function monthLabel(value: string | null | undefined): string {
  if (!value) return "—";
  const first = value.split("..")[0] ?? value;
  const iso = /^\d{4}-\d{2}$/.test(first) ? `${first}-01` : first;
  const date = parseISO(iso);
  if (Number.isNaN(date.getTime())) return value;
  return capitalize(format(date, "LLLL yyyy", { locale: dateLocale() }));
}

/** The current month as "YYYY-MM" on the viewer's clock. */
export const currentMonth = () => format(new Date(), "yyyy-MM");

/** Today as "YYYY-MM-DD" on the viewer's clock. */
export const todayIso = () => format(new Date(), "yyyy-MM-dd");

/** Months from `back` before to `ahead` after the current one, newest first, as "YYYY-MM". */
export function monthRange(back: number, ahead: number): string[] {
  const now = parseISO(`${currentMonth()}-01`);
  const months: string[] = [];
  for (let offset = ahead; offset >= -back; offset -= 1) months.push(format(addMonths(now, offset), "yyyy-MM"));
  return months;
}

/** "2026-11-17T09:30:00Z" → "17.11.2026 09:30" (local time). */
export function dateTimeLabel(value: string | null | undefined): string {
  if (!value) return "—";
  const date = parseISO(value);
  if (Number.isNaN(date.getTime())) return value;
  return format(date, "dd.MM.yyyy HH:mm");
}

/** Picks the Russian text in the Russian UI when there is one, else the Uzbek. */
export function localized(uzText: string | null | undefined, ruText: string | null | undefined): string {
  if (useLocaleStore.getState().locale === "ru" && ruText) return ruText;
  return uzText || ruText || "";
}

/** "sales, salary" in the current UI language, for a stale period's note. */
export const staleReasonsText = (reasons: readonly string[]) =>
  reasons.map((reason) => (hasMessage(`payrollV2.staleReason.${reason}`) ? t(`payrollV2.staleReason.${reason}` as MessageKey) : reason)).join(", ");

// ---------------------------------------------------------------- errors
/** One translated toast for a failed request: 409 stale (recalculate first; `inputs` — the freeze's own check), 409
 * busy (a calculation holds the month), 409 closed month (a salary dated into it), 409 has entries (a period with typed
 * money is not deleted), 409 overlap, 409 not paid, 409 state (closed period), 403, 400 validation, else the fallback. */
export function toastError(error: unknown, fallback: MessageKey = "payrollV2.error.generic") {
  if (error instanceof HttpError) {
    if (error.status === 409 && error.code === "stale") {
      // `inputs`: the freeze recalculated the month and got other money (the period is now marked stale)
      if (error.fields.staleReasons === "inputs" && error.fields.changed)
        toast.error(t("payrollV2.error.staleInputs", { count: error.fields.changed }));
      else toast.error(t("payrollV2.error.stale"));
      return;
    }
    if (error.status === 409 && error.code === "busy") {
      toast.error(t("payrollV2.error.busy"));
      return;
    }
    if (error.status === 409 && error.code === "closed_month") {
      toast.error(t("payrollV2.error.closedMonth", { date: error.fields.paidUntil ?? "" }));
      return;
    }
    if (error.status === 409 && error.code === "has_entries") {
      toast.error(t("payrollV2.error.hasEntries"), { description: error.message || undefined });
      return;
    }
    if (error.status === 409 && error.fields.periodStart === "overlap") {
      toast.error(t("payrollV2.error.overlap"), { description: error.message || undefined });
      return;
    }
    if (error.status === 409 && error.code === "not_paid") {
      toast.error(t("payrollV2.error.notPaid"));
      return;
    }
    if (error.status === 409 && error.code === "state") {
      toast.error(t("payrollV2.error.state"), { description: error.message || undefined });
      return;
    }
    if (error.status === 403) {
      toast.error(t("payrollV2.error.forbidden"));
      return;
    }
    if (error.status === 400) {
      const fields = Object.entries(error.fields)
        .map(([name, message]) => `${name}: ${message}`)
        .join("; ");
      toast.error(t("payrollV2.error.validation"), { description: [error.message, fields].filter(Boolean).join(" — ") || undefined });
      return;
    }
    if (error.status === 404) {
      toast.error(t("payrollV2.error.notFound"));
      return;
    }
    if (error.status === 409) {
      toast.error(t("payrollV2.error.conflict"), { description: error.message || undefined });
      return;
    }
  }
  console.error(error);
  toast.error(t(fallback));
}

/** Copies text to the clipboard and says so. */
export async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(t("payrollV2.toast.copied"));
  } catch {
    toast.error(t("payrollV2.toast.copyFailed"));
  }
}
