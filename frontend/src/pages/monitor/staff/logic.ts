/* The Staff view's reckoning, as plain functions: which people the filters and the search show, the counts' chips,
   how a branch's position is written and opened on a map, what the person and branch dialogs send, and the import's
   addresses. */
import type { Lang } from "../../../lib/i18n";
import type { Columns, StBranch, StEmployee, StSchedule, StaffPage } from "./types";

export const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;

/** The list's filters: "" = all; NONE = without one (branch, department). */
export interface StFilters {
  branch: string;
  department: string;
  status: "active" | "left" | "all";
  telegram: "all" | "bound" | "unbound";
  q: string;
}

export const NONE = "-";
export const NO_FILTERS: StFilters = { branch: "", department: "", status: "active", telegram: "all", q: "" };

/** Letters and digits only, small: "+998 90 123" finds "+998901234567", "aziz k" finds "Aziz Karimov". */
function plain(value: string): string {
  return value.toLowerCase().replace(/[\s+\-().]/g, "");
}

/** Whether one person passes the filters and the search (name, position or phone). */
export function passes(e: StEmployee, f: StFilters): boolean {
  if (f.status !== "all" && e.status !== f.status) return false;
  if (f.branch && (f.branch === NONE ? e.branch : e.branch !== f.branch)) return false;
  if (f.department && (f.department === NONE ? e.department : e.department !== f.department)) return false;
  if (f.telegram === "bound" && !e.bound) return false;
  if (f.telegram === "unbound" && e.bound) return false;
  const q = plain(f.q.trim());
  if (!q) return true;
  return [e.full_name, e.position, e.phone ?? ""].some((v) => plain(v).includes(q));
}

export function shown(page: StaffPage, f: StFilters): StEmployee[] {
  return page.employees.filter((e) => passes(e, f));
}

/** The counts' chips for branches or departments: each with people working there, the most first, then by name;
 *  "" (none) last. */
export function tally(counts: Record<string, number>, names: { id: string; name: string }[]): { id: string; name: string; n: number }[] {
  const named = new Map(names.map((x) => [x.id, x.name]));
  return Object.entries(counts)
    .filter(([, n]) => n > 0)
    .map(([id, n]) => ({ id, name: id ? named.get(id) ?? id : "", n }))
    .sort((a, b) => Number(!a.id) - Number(!b.id) || b.n - a.n || a.name.localeCompare(b.name));
}

/** "41.2995, 69.2401", or "" without a position. */
export function positionText(b: Pick<StBranch, "lat" | "lon">): string {
  return b.lat === null || b.lon === null ? "" : `${b.lat}, ${b.lon}`;
}

/** The branch on a map, in a new tab (a link only: the page loads nothing from there). */
export function mapLink(b: Pick<StBranch, "lat" | "lon">): string {
  return b.lat === null || b.lon === null ? "" : `https://www.google.com/maps?q=${b.lat},${b.lon}`;
}

/** Working hours as the dialog holds them: empty strings when the person has none of their own. */
export interface Hours {
  start: string;
  end: string;
  off: string[];
}

export function hoursOf(s: StSchedule | null | undefined): Hours {
  return s ? { start: s.start, end: s.end, off: [...s.days_off] } : { start: "", end: "", off: [] };
}

/** What the dialog sends for working hours: null when nothing is filled (the company's own hours). */
export function scheduleBody(h: Hours): StSchedule | null {
  if (!h.start && !h.end && !h.off.length) return null;
  return { start: h.start, end: h.end, days_off: DAYS.filter((d) => h.off.includes(d)) };
}

/** Whether hours end before they start: a night shift, ending the next morning. */
export function isNight(start: string, end: string): boolean {
  return /^\d\d:\d\d$/.test(start) && /^\d\d:\d\d$/.test(end) && end < start;
}

/** "09:00–18:00 · off: Sat, Sun" for a row ("22:00–06:00 (next day)" for a night shift); "" when they keep the
 *  company's hours. */
export function hoursText(s: StSchedule | null, days: Record<string, string>, hoursTpl: string, offTpl: string,
                          nightTpl: string = hoursTpl): string {
  if (!s) return "";
  const parts = [(isNight(s.start, s.end) ? nightTpl : hoursTpl).replace("{start}", s.start).replace("{end}", s.end)];
  if (s.days_off.length) parts.push(offTpl.replace("{days}", s.days_off.map((d) => days[d] ?? d).join(", ")));
  return parts.join(" · ");
}

/** A day as the page writes it: "20.10" in the current year, "20.10.2027" otherwise; "" for none. */
export function shortDay(iso: string | null | undefined, today: string): string {
  if (!iso || !/^\d{4}-\d\d-\d\d$/.test(iso)) return "";
  const [y, m, d] = iso.split("-");
  return y === today.slice(0, 4) ? `${d}.${m}` : `${d}.${m}.${y}`;
}

/** YYYY-MM-DD `days` after (or before, negative) another, by the calendar. */
export function addDays(iso: string, days: number): string {
  const t = Date.parse(`${iso}T00:00:00Z`);
  return Number.isNaN(t) ? iso : new Date(t + days * 86400000).toISOString().slice(0, 10);
}

/** Whether new hours from `from` are a correction of past days, start today, or wait for a day ahead. */
export function hoursWhen(from: string, today: string): "past" | "today" | "ahead" {
  if (!from || from === today) return "today";
  return from < today ? "past" : "ahead";
}

/** Hours as a short line, or the company's: "10:00–18:00 · off: Sun". */
export function hoursLine(s: StSchedule | null, days: Record<string, string>, hoursTpl: string, offTpl: string,
                          nightTpl: string, companyText: string): string {
  return s ? hoursText(s, days, hoursTpl, offTpl, nightTpl) : companyText;
}

/** The import's address: the file's name, the sheet and header row when chosen, the columns when chosen (JSON), and
 *  the page's language for the server's sentences. */
export function importPath(action: "preview" | "apply", file: string, lang: Lang, sheet?: string, headerRow?: number,
                           columns?: Columns | null): string {
  const p = new URLSearchParams({ name: file });
  if (sheet) p.set("sheet", sheet);
  if (headerRow) p.set("header_row", String(headerRow));
  if (columns) p.set("columns", JSON.stringify(columns));
  p.set("lang", lang);
  return `/api/staff/import/${action}?${p.toString()}`;
}

/** The columns chosen in the dialog, without the fields left out. */
export function chosen(columns: Columns): Columns {
  return Object.fromEntries(Object.entries(columns).filter(([, c]) => Boolean(c))) as Columns;
}

/** YYYY-MM-DD of a moment on the company's clock (an invite's end), or "". */
export function dayOf(iso: string | null, timezone: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
  } catch {
    return iso.slice(0, 10);
  }
}
