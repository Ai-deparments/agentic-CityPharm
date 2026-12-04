// Date helpers for the Time Off module. All inputs/outputs are ISO `yyyy-MM-dd` strings.
import { addDays, differenceInCalendarDays, endOfMonth, format, parseISO, startOfMonth } from "date-fns";
import { t } from "@/i18n";
import type { DateRange } from "../data/types";

/** The reference filter range on every list (frames 32, 36, 38). */
const THIS_YEAR = new Date().getFullYear();
/** This calendar year (a fixed 2023 range hid every real request — audit 26.11). */
export const DEFAULT_RANGE: DateRange = { from: `${THIS_YEAR}-01-01`, to: `${THIS_YEAR}-12-31` };

/** The reference calendar month (frame 37). */
export const DEFAULT_MONTH = `${THIS_YEAR}-${String(new Date().getMonth() + 1).padStart(2, "0")}-01`;

export const toIso = (date: Date) => format(date, "yyyy-MM-dd");

export const addIsoDays = (iso: string, days: number) => toIso(addDays(parseISO(iso), days));

/** Inclusive number of calendar days: 01 Mar → 03 Mar = 3. */
export const inclusiveDays = (from: string, to: string) => Math.max(1, differenceInCalendarDays(parseISO(to), parseISO(from)) + 1);

/** True when [from, to] intersects the range (ISO strings compare lexicographically). */
export const overlapsRange = (from: string, to: string, range: DateRange | null | undefined) =>
  !range || (from <= range.to && to >= range.from);

export const monthRange = (monthIso: string): DateRange => {
  const date = parseISO(monthIso);
  return { from: toIso(startOfMonth(date)), to: toIso(endOfMonth(date)) };
};

/** "3 kun" */
export const daysLabel = (days: number) => t("time-off.label.days", { count: days });

/** "+3 kun" / "−3 kun" (typographic minus). */
export const signedDaysLabel = (days: number) =>
  days < 0 ? t("time-off.label.daysMinus", { count: Math.abs(days) }) : t("time-off.label.daysPlus", { count: days });
