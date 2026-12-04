// Human-readable service lengths ("3 yil 1 oy 13 kun"). The only place that turns a duration into words.
import { intervalToDuration, parseISO } from "date-fns";
import { t } from "@/i18n";

/** "3 yil 1 oy 13 kun" (frame 101). Zero units are skipped. */
export function serviceLength(from: string, to: string): string {
  const duration = intervalToDuration({ start: parseISO(from), end: parseISO(to) });
  const parts = [
    duration.years ? t("reports.duration.years", { count: duration.years }) : null,
    duration.months ? t("reports.duration.months", { count: duration.months }) : null,
    duration.days ? t("reports.duration.days", { count: duration.days }) : null,
  ].filter((part): part is string => part !== null);
  return parts.length ? parts.join(" ") : t("reports.duration.zeroDays");
}

/** "3 yil 10 oy" — the compact form used in the tenure table and summary. */
export function tenureShort(months: number): string {
  const years = Math.floor(months / 12);
  const rest = months % 12;
  const parts = [years ? t("reports.duration.years", { count: years }) : null, rest ? t("reports.duration.months", { count: rest }) : null].filter(
    (part): part is string => part !== null,
  );
  return parts.length ? parts.join(" ") : t("reports.duration.lessThanMonth");
}
