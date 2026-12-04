// Duration helpers shared by the work-schedule list, drawer and validation. Money goes through `@/lib/format` (formatMoney).
import { t } from "@/i18n";

/** 480 → "8 soat 00 daq" (display). */
export const formatMinutes = (minutes: number) => t("settings.schedules.duration", { hours: Math.floor(minutes / 60), minutes: String(minutes % 60).padStart(2, "0") });

/** 480 → "8:00" (editable input text). */
export const toHoursText = (minutes: number) => `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;

/** "8:30", "8h 00", "8h00m", "7.5", "8" → minutes; null when unreadable. */
export function parseDuration(input: string): number | null {
  const text = input.trim().toLowerCase();
  if (!text) return null;
  const hm = text.match(/^(\d{1,2})\s*h\s*(\d{1,2})?\s*m?$/);
  if (hm) return Number(hm[1]) * 60 + Number(hm[2] ?? 0);
  const colon = text.match(/^(\d{1,2}):(\d{2})$/);
  if (colon) return Number(colon[1]) * 60 + Number(colon[2]);
  const decimal = text.match(/^(\d{1,2})(?:\.(\d+))?$/);
  if (decimal) return Math.round(Number(text) * 60);
  return null;
}

/** "09:00" → minutes since midnight; null when unreadable. */
export function parseClock(input: string): number | null {
  const m = input.trim().match(/^(\d{1,2}):(\d{2})$/);
  if (!m) return null;
  const h = Number(m[1]);
  const min = Number(m[2]);
  if (h > 23 || min > 59) return null;
  return h * 60 + min;
}
