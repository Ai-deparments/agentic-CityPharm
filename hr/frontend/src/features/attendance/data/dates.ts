// Dates the attendance pages start from: today and the default filter range.
import { format, startOfMonth, subMonths } from "date-fns";

export const TODAY = new Date();
export const TODAY_ISO = format(TODAY, "yyyy-MM-dd");

/** Default filter range on every list page: first day of the month two months ago → today. */
export const DEFAULT_RANGE = { from: format(startOfMonth(subMonths(TODAY, 2)), "yyyy-MM-dd"), to: TODAY_ISO };
