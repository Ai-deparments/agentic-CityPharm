// "40 soat 30 daq" / "-13 soat 30 daq" / "-" for zero. Labels come from the payroll dictionary.
import { t } from "@/i18n";

export function formatMinutes(minutes: number, emptyLabel = "-"): string {
  if (minutes === 0) return emptyLabel;
  const sign = minutes < 0 ? "-" : "";
  const abs = Math.abs(minutes);
  const hours = Math.floor(abs / 60);
  const rest = abs % 60;
  return sign + (rest === 0 ? t("payroll.time.hours", { hours }) : t("payroll.time.hoursMinutes", { hours, minutes: String(rest).padStart(2, "0") }));
}
