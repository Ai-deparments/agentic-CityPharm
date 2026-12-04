// Uzbek formatting, same conventions as web/src/lib/format.ts (dd.MM.yyyy, HH:mm, space-grouped numbers).
import { currencyUnit } from "@/lib/brand";
import { t } from "@/i18n";
const pad = (n: number) => String(n).padStart(2, "0");

export function formatDate(iso: string): string {
  const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (day) return `${day[3]}.${day[2]}.${day[1]}`;
  const d = new Date(iso);
  return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`;
}

export function formatTime(iso: string): string {
  const d = new Date(iso);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const formatDateTime = (iso: string) => `${formatDate(iso)}, ${formatTime(iso)}`;

export function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace(".", ",")} MB`;
}

/** "+998901234545" → "+998 ** *** ** 45" (UX §4.4 step 1). */
export function maskPhone(e164: string): string {
  const digits = e164.replace(/\D/g, "");
  return digits.length < 4 ? e164 : `+${digits.slice(0, 3)} ** *** ** ${digits.slice(-2)}`;
}

/** Normalises free input to E.164 with the +998 default; returns null when it cannot be a valid Uzbek mobile number. */
export function toE164(input: string): string | null {
  let digits = input.replace(/\D/g, "");
  if (digits.length === 9) digits = `998${digits}`;
  return /^998\d{9}$/.test(digits) ? `+${digits}` : null;
}

/** 192 → "3 soat 12 daqiqa" (Uzbek, as the status line says it). */
export function formatDuration(minutes: number): string {
  const total = Math.max(0, Math.floor(minutes));
  const h = Math.floor(total / 60);
  const m = total % 60;
  if (h && m) return t("dur.hm", { h, m });
  if (h) return t("dur.h", { h });
  return t("dur.m", { m });
}

/** 6500000 → "6 500 000 soʻm" (space-grouped, no decimals; the unit is the company's currency: lib/brand.ts). */
export function formatSom(amount: number): string {
  const sign = amount < 0 ? "−" : "";
  const digits = String(Math.round(Math.abs(amount))).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  return `${sign}${digits} ${currencyUnit()}`;
}

/** "2026-11-20" → "20.11" */
export function formatDayMonth(isoDate: string): string {
  const [, m, d] = isoDate.split("-");
  return `${d}.${m}`;
}

/** "2026-11" ± n months. */
export function shiftMonth(month: string, delta: number): string {
  const [y, m] = month.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1 + delta, 1));
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}`;
}

/** 1240 → "1,2 km", 85 → "85 m". */
export function formatMeters(m: number): string {
  return m >= 1000 ? `${(m / 1000).toFixed(1).replace(".", ",")} km` : `${Math.round(m)} m`;
}
