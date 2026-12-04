// Duration / clock formatting used by every attendance screen ("8 soat", "8 soat 30 daqiqa", "+ 30 daqiqa", "00:00:05", "48 soat").
// Words come from the dictionary (`attendance.duration.*`); numbers and calculations are untouched.
import { t } from "@/i18n";

const pad = (n: number) => String(n).padStart(2, "0");

/** 510 → "8 soat 30 daqiqa", 480 → "8 soat", 45 → "45 daqiqa", 0 → "0 soat". */
export const formatDuration = (minutes: number): string => {
  const abs = Math.abs(Math.round(minutes));
  const h = Math.floor(abs / 60);
  const m = abs % 60;
  if (h === 0 && m === 0) return t("attendance.duration.zero");
  if (h === 0) return t("attendance.duration.minutes", { m });
  if (m === 0) return t("attendance.duration.hours", { h });
  return t("attendance.duration.hoursMinutes", { h, m });
};

/** Deficit column: +30 → "+ 30 daqiqa", -75 → "- 1 soat 15 daqiqa", 0 → "0 soat". */
export const formatSigned = (minutes: number): string => {
  if (minutes === 0) return t("attendance.duration.zero");
  return `${minutes > 0 ? "+" : "-"} ${formatDuration(minutes)}`;
};

/** Stat cards: 2880 → "48 soat" (whole hours, as in the reference). */
export const formatHours = (minutes: number): string => t("attendance.duration.hours", { h: Math.round(minutes / 60) });

/** Live timer on the clock button: 28805 s → "08:00:05" (24-hour stopwatch, no English unit letters). */
export const formatTimer = (seconds: number): string => {
  const total = Math.max(0, Math.floor(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return `${pad(h)}:${pad(m)}:${pad(s)}`;
};

/** "HH:mm" of a Date in local time. */
export const clockTime = (date: Date): string => `${pad(date.getHours())}:${pad(date.getMinutes())}`;

/** "HH:mm:ss" of a Date in local time. */
export const clockTimeSeconds = (date: Date): string => `${clockTime(date)}:${pad(date.getSeconds())}`;

/** "08:30" → 510. Returns null when the text is not a valid HH:mm. */
export const parseHHmm = (text: string): number | null => {
  const match = /^(\d{1,2}):(\d{2})$/.exec(text.trim());
  if (!match) return null;
  const h = Number(match[1]);
  const m = Number(match[2]);
  if (h > 23 || m > 59) return null;
  return h * 60 + m;
};

/** 510 → "08:30". */
export const toHHmm = (minutes: number): string => `${pad(Math.floor(minutes / 60))}:${pad(minutes % 60)}`;

/** Minutes between two "HH:mm" clock times on the same day. */
export const minutesBetween = (from: string, to: string): number => (parseHHmm(to) ?? 0) - (parseHHmm(from) ?? 0);
