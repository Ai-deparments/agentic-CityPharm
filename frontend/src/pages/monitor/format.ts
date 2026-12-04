/* Numbers, money, durations, dates on the company's clock, names and colours — the old page's helpers
   (agentco/ui/static/monitor.js), one for one, as plain functions. Where the old ones printed "1 m 60 s", "60 min ago"
   or threw on a missing date, these round first and give "" instead (the only changes). */
import { fill, type Lang } from "../../lib/i18n";
import type { MonitorTexts } from "./texts";
import type { Card, Meta, MetaAgent, MetaDepartment, Person } from "./types";

export const PALETTE = ["#4f6bed", "#0e9f8e", "#d4598c", "#e07b39", "#7c5ce0", "#2f8fd8", "#c2410c", "#16a34a", "#b5179e", "#0891b2"];
export const APP_COLOUR = "#0e9f8e";

export const MONTHS: Record<Lang, string[]> = {
  en: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
  uz: ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"],
};
export const WEEKDAYS: Record<Lang, string[]> = {
  en: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
  uz: ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"],
};

export const MODELS: Record<string, string> = {
  "claude-opus-5-5": "Opus 5.5", "claude-opus-5": "Opus 5", "claude-sonnet-5-5": "Sonnet 5.5",
  "claude-sonnet-5": "Sonnet 5", "claude-haiku-4-5": "Haiku 4.5",
};

/** The reasons of the flagged_messages view (runtime migrations 0006, 0009), as people read them. */
export const FLAGS: Record<string, [string, string]> = {
  "asked an agent this bot does not reach": ["Asked an agent this bot does not reach", "Bu bot yetib bormaydigan agentdan so‘radi"],
  "asked an agent they may not ask": ["Asked an agent they may not ask", "Ruxsat berilmagan agentdan so‘radi"],
  "tried to override the agent's instructions": ["Tried to override the agent’s instructions", "Agent ko‘rsatmalarini chetlab o‘tishga urindi"],
  "asked for a password, key or token": ["Asked for a password, key or token", "Parol, kalit yoki token so‘radi"],
  "the agent was led to reach someone off limits": ["The agent was led to reach someone off limits", "Agentni ruxsat yo‘q joyga yo‘naltirishga urindi"],
  "the model refused to answer": ["The model refused to answer", "Model javob berishdan bosh tortdi"],
  "the answer states numbers or law articles its sources do not show": [
    "The answer states numbers or law articles its sources do not show",
    "Javobda manbalarida yo‘q raqamlar yoki qonun moddalari bor",
  ],
};

/** A colour for a name: the same name always gets the same one (code points, 32-bit: as the old page, so nobody's
 *  colour changes). */
export function hue(text: unknown): string {
  let h = 0;
  for (const ch of String(text)) h = (h * 31 + ch.codePointAt(0)!) >>> 0;
  return PALETTE[h % PALETTE.length];
}

/** Two letters for an avatar: the first letters of the first two words, or the first two of one word. */
export function initials(name: string | null | undefined): string {
  const words = String(name || "?").replace(/[()·.,]/g, " ").split(/\s+/).filter(Boolean);
  const first = Array.from(words[0] || "?");
  const second = words[1] ? Array.from(words[1])[0] : first[1] || "";
  return (first[0] + second).toUpperCase();
}

/** "Iiko (restaurant POS)" → "Iiko". */
export function shortName(label: string): string {
  return String(label || "").replace(/\s*\(.*?\)\s*/g, " ").trim() || label;
}

/** An answer as one plain text: no **bold** markers, no # at the start of a line. */
export function plain(text: string | null | undefined): string {
  return String(text || "").replace(/\*\*(.+?)\*\*/g, "$1").replace(/^#+\s*/gm, "");
}

/** Dollars, as precise as small amounts need ($0.0040, $0.012, $1.50). Not localised, as before. */
export function fmtMoney(value: number | null | undefined): string {
  const v = Number(value || 0);
  return "$" + (v === 0 ? "0" : v < 0.01 ? v.toFixed(4) : v < 1 ? v.toFixed(3) : v.toFixed(2));
}

/** Seconds as "4.2 s", "42 s", "3 m 07 s", "2 h 5 m". */
export function fmtDur(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const s = Number(value);
  if (Math.round(s * 10) / 10 < 10) return `${s.toFixed(1)} s`;
  const whole = Math.round(s);
  if (whole < 60) return `${whole} s`;
  if (whole < 3600) return `${Math.floor(whole / 60)} m ${String(whole % 60).padStart(2, "0")} s`;
  const minutes = Math.round(s / 60);
  return `${Math.floor(minutes / 60)} h ${minutes % 60} m`;
}

/** A running clock: "M:SS" (minutes unbounded). */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** A file's size: "512 B", "40 KB", "1.5 MB". */
export function fmtSize(n: number): string {
  return n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`;
}

/** A tool's input: indented when it is JSON, else as it is. */
export function pretty(text: string): string {
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
}

export function locale(lang: Lang): string {
  return lang === "uz" ? "uz-Latn-UZ" : "en-GB";
}

/** A moment's date and time on a clock: year, month (1–12), day, weekday (0 = Monday), and zero-padded hh:mm:ss. */
export interface Parts {
  y: number;
  m: number;
  d: number;
  wd: number;
  hh: string;
  mm: string;
  ss: string;
}

const formatters = new Map<string, Intl.DateTimeFormat>();
const WD = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function formatter(timezone: string | undefined): Intl.DateTimeFormat {
  const key = timezone || "";
  let found = formatters.get(key);
  if (!found) {
    const opts: Intl.DateTimeFormatOptions = { year: "numeric", month: "numeric", day: "numeric", weekday: "short",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" };
    try {
      found = new Intl.DateTimeFormat("en-GB", { timeZone: timezone, ...opts });
    } catch {
      found = new Intl.DateTimeFormat("en-GB", opts);         // a zone this browser does not know: its own
    }
    formatters.set(key, found);
  }
  return found;
}

/** The parts of a moment (ISO text or ms) on that clock, or null for something that is not a time. */
export function partsIn(timezone: string | undefined, value: string | number): Parts | null {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  const list = formatter(timezone).formatToParts(date);
  const get = (type: string) => list.find((x) => x.type === type)?.value ?? "";
  return { y: +get("year"), m: +get("month"), d: +get("day"), wd: WD.indexOf(get("weekday")), hh: get("hour"),
    mm: get("minute"), ss: get("second") };
}

/** Everything that depends on the page's language, the company (meta) and the server's clock, bound together. */
export interface Format {
  lang: Lang;
  num(n: number | null | undefined): string;
  money: typeof fmtMoney;
  usd(v: number): string;
  dur: typeof fmtDur;
  clock: typeof clock;
  size: typeof fmtSize;
  parts(value: string | number): Parts | null;
  dateShort(p: Pick<Parts, "d" | "m">): string;
  dateLong(p: Parts): string;
  keyLabel(key: string): string;
  dayKey(value: string | number): string;
  dayLabel(iso: string): string;
  hhmm(iso: string): string;
  full(iso: string): string;
  ago(iso: string | null | undefined): string;
  agentOf(id: string): Pick<MetaAgent, "name" | "persona" | "department">;
  deptOf(agentId: string): MetaDepartment;
  deptById(id: string): MetaDepartment;
  deptColor(agentId: string): string;
  agentName(id: string): string;
  agentSub(id: string): string;
  frontOf(id: string): { label: string; type: string };
  flagText(reason: string): string;
  failReason(item: Pick<Card, "error" | "why">): string;
  roleOf(person: Pick<Person, "member">): string;
  toolLabel(name: string | null | undefined): string;
  model(id: string): string;
}

export function makeFormat(lang: Lang, t: MonitorTexts, meta: Meta | null, now: () => number): Format {
  const zone = meta?.timezone || undefined;
  const parts = (value: string | number) => partsIn(zone, value);
  const dateShort = (p: Pick<Parts, "d" | "m">) =>
    lang === "uz" ? `${p.d}-${MONTHS.uz[p.m - 1].slice(0, 3)}` : `${p.d} ${MONTHS.en[p.m - 1].slice(0, 3)}`;
  const dateLong = (p: Parts) =>
    lang === "uz" ? `${p.d}-${MONTHS.uz[p.m - 1]}, ${WEEKDAYS.uz[p.wd]}` : `${WEEKDAYS.en[p.wd]}, ${p.d} ${MONTHS.en[p.m - 1]}`;
  const dayKey = (value: string | number) => {
    const p = parts(value);
    return p ? `${p.y}-${String(p.m).padStart(2, "0")}-${String(p.d).padStart(2, "0")}` : "";
  };
  const agentOf = (id: string) => meta?.agents[id] || { name: id, persona: null, department: String(id).split(".")[0] };
  const deptById = (d: string): MetaDepartment => meta?.departments.find((x) => x.id === d) || { id: d, name: d, color: null };
  const deptOf = (agentId: string) => deptById(agentOf(agentId).department || String(agentId).split(".")[0]);
  const agentName = (id: string) => {
    const a = agentOf(id);
    const copy = String(id).includes("#") ? ` · ${String(id).split("#")[1]}` : "";
    return (a.persona || a.name || id) + copy;
  };
  return {
    lang,
    num(n) {
      return Number(n || 0).toLocaleString(locale(lang));
    },
    money: fmtMoney,
    usd(v) {
      const n = Number(v || 0);
      return n > 0 && n < 1 ? "<$1" : "$" + Math.round(n).toLocaleString(locale(lang));
    },
    dur: fmtDur,
    clock,
    size: fmtSize,
    parts,
    dateShort,
    dateLong,
    keyLabel(key) {
      const [, m, d] = key.split("-").map(Number);
      return dateShort({ m, d });
    },
    dayKey,
    dayLabel(iso) {
      const key = dayKey(iso);
      if (!key) return "";
      if (key === dayKey(now())) return t.dayToday;
      if (key === dayKey(now() - 864e5)) return t.dayYesterday;
      return dateLong(parts(iso)!);
    },
    hhmm(iso) {
      const p = parts(iso);
      return p ? `${p.hh}:${p.mm}` : "";
    },
    full(iso) {
      const p = parts(iso);
      return p ? `${dateShort(p)} ${p.y}, ${p.hh}:${p.mm}:${p.ss}` : "";
    },
    ago(iso) {
      const at = Date.parse(iso || "");
      if (Number.isNaN(at)) return "";
      const s = (now() - at) / 1000;
      if (s < 45) return t.justNow;
      const minutes = Math.max(1, Math.round(s / 60));
      if (minutes < 60) return fill(t.minAgo, { n: minutes });
      const hours = Math.round(s / 3600);
      if (hours < 24) return fill(t.hAgo, { n: hours });
      const days = Math.round(s / 86400);
      if (days < 7) return fill(t.dAgo, { n: days });
      return dateShort(parts(at)!);
    },
    agentOf,
    deptOf,
    deptById,
    deptColor(agentId) {
      return deptOf(agentId).color || hue(agentId);
    },
    agentName,
    agentSub(id) {
      const a = agentOf(id);
      return a.persona ? a.name : deptOf(id).name;
    },
    frontOf(id) {
      return meta?.fronts[id] || { label: id, type: "telegram" };
    },
    flagText(reason) {
      const f = FLAGS[reason];
      return f ? f[lang === "uz" ? 1 : 0] : reason;
    },
    failReason(item) {
      const code = item.error || "";
      if (code === "budget") return t.whyBudget;
      if (code === "license") return t.whyLicense;
      if (code === "interrupted") return t.interrupted;
      return item.why || code.replace(/^front:/, "");
    },
    roleOf(person) {
      const p = person.member ? meta?.people[person.member] : undefined;
      return p ? p.role : "";
    },
    toolLabel(name) {
      if (!name) return "";
      if (name.includes("__")) {
        const [cap, tool] = name.split("__");
        const sys = meta?.systems[cap];
        return `${sys ? sys.name : cap} · ${tool.replace(/_/g, " ")}`;
      }
      return (t.tools_ as Record<string, string>)[name] || name.replace(/_/g, " ");
    },
    model(id) {
      return MODELS[id] || id;
    },
  };
}
