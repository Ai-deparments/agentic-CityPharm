/* What the setup page shows, from /api/setup/overview (agentco/apps/pages/services/setup.Setup.overview): the company set up here, or
   none yet; and the steps that get it running, each with its state, what it says and the button that does it. Pure:
   the page renders these, the tests check them. */
import { fill, type Lang } from "../../lib/i18n";
import type { SetupKey, SetupTexts } from "./texts";

export interface License {
  state: "valid" | "grace" | "missing" | "invalid" | "ended" | string;
  valid_until?: string;
  days_left?: number;
  stops_on?: string;
  error?: string;
}

export interface Backup {
  state: "ok" | "failed" | "none" | "off";
  at?: string;
  ago?: number | null;
  n?: number;
  error?: string;
}

export interface Company {
  name: string;
  id: string;
  folder: string;
  error?: string;                          // a company.yaml with a mistake: only `folder` and this
  running: boolean;
  how?: string;
  described: boolean;
  autostart: boolean;
  licensing: boolean;
  license: License;
  provider: string;
  key: boolean;
  telegram: boolean;
  owner: string | null;
  groups: number;
  db: { ok: boolean; url?: string; code?: string; detail?: string };
  spent: number;
  budget: number;
  approvals: number;
  departments: number;
  agents: number;
  connectors: { capability: string; label: string; name: string; mode: string; missing: string[] }[];
  backup: Backup;
  people: { name: string; role: string; owner: boolean; linked: boolean }[];
  teams: { id: string; name: string }[];
  documents: { path: string; size: number }[];
  web: { accounts: boolean; always_on: boolean; port: number; public_url: string };
}

export interface Overview {
  company: Company | null;
  session: { id: string; action: string; state: string; events: number; pending: number | null } | null;
  home: string;
  lang: Lang;
  server: { platform: string; root: boolean };
}

/** What a step says: a text of texts.ts and what goes into it (a part may be a text itself: " · 3 groups"). */
export interface Said {
  key: SetupKey;
  vars?: Record<string, string | number | Said>;
}

/** A Said in words, in the page's language. */
export function say(t: SetupTexts, said: Said): string {
  const vars: Record<string, string | number> = {};
  for (const [name, value] of Object.entries(said.vars ?? {})) vars[name] = typeof value === "object" ? say(t, value) : value;
  return fill(t[said.key], vars);
}

export interface Step {
  title: SetupKey;
  status: "ok" | "warn" | "bad" | "info";
  text: Said;
  act?: string;                            // what its button does: "step:key", "license", "web:accounts" …
  label?: SetupKey;
  optional?: boolean;                      // a reminder, never what blocks "All set"
  next?: boolean;                          // the first step to do: its button is the primary one
}

export function steps(c: Company, platform: string): Step[] {
  const out: Step[] = [];
  if (c.licensing) {
    const L = c.license || { state: "missing" };
    out.push({
      title: "sLicense", status: L.state === "valid" ? "ok" : L.state === "grace" ? "warn" : "bad",
      text: L.state === "valid" ? { key: "licOk", vars: { until: L.valid_until ?? "", days: L.days_left ?? "" } }
        : L.state === "grace" ? { key: "licGrace", vars: { until: L.valid_until ?? "", stop: L.stops_on ?? "" } }
          : L.state === "missing" ? { key: "licMissing" } : { key: "licBad", vars: { why: L.error || "" } },
      act: "license", label: "bUpload",
    });
  }
  const sub = c.provider === "claude-code";
  out.push({ title: "sKey", status: sub ? "warn" : c.key ? "ok" : "bad",
             text: { key: sub ? "keySub" : c.key ? "keyOk" : "keyMissing" }, act: "step:key",
             label: c.key || sub ? "bChange" : "bAdd" });
  out.push({ title: "sTg", status: c.telegram ? (c.owner ? "ok" : "warn") : "bad",
             text: !c.telegram ? { key: "tgMissing" } : !c.owner ? { key: "tgNoOwner" }
               : { key: "tgOk", vars: { owner: c.owner, groups: c.groups ? { key: "tgGroups", vars: { n: c.groups } } : "" } },
             act: "step:telegram", label: c.telegram ? (c.owner ? "bChange" : "bLink") : "bConnect" });
  out.push({ title: "sDesc", status: c.described ? "ok" : "warn", optional: true,
             text: { key: c.described ? "descOk" : "descMissing" }, act: "step:company",
             label: c.described ? "bChange" : "bDescribe" });
  const used = c.connectors.filter((x) => x.mode !== "off");
  const real = used.filter((x) => x.mode === "real");
  const needKey = real.filter((x) => x.missing.length).length;
  out.push({ title: "sConn", status: needKey ? "warn" : "info", optional: true,
             text: used.length ? { key: "connLine", vars: { real: real.length, demo: used.length - real.length,
                                                            missing: needKey ? { key: "connMissing", vars: { n: needKey } } : "" } }
               : { key: "connNone" },
             act: used.length ? "step:connect" : undefined, label: "bSystems" });
  out.push({ title: "sDb", status: c.db?.ok ? "ok" : "bad", text: { key: c.db?.ok ? "dbOk" : "dbMissing" } });
  const linux = platform.startsWith("linux");
  out.push({ title: "sRun", status: c.running ? (!c.autostart && linux ? "warn" : "ok") : "bad",
             text: { key: c.running ? (c.autostart ? "runAuto" : linux ? "runNoAuto" : "runOk") : "runStopped" },
             act: "step:start", label: "bStart" });
  const w = c.web || { accounts: false, always_on: false, port: 8200, public_url: "" };
  const where = w.public_url || `http://127.0.0.1:${w.port || 8200}`;
  out.push({ title: "sWeb", status: w.accounts ? "ok" : c.running ? "bad" : "info", optional: !c.running && !w.accounts,
             text: w.accounts ? { key: w.always_on ? "webOkAlways" : "webOk", vars: { url: where } } : { key: "webNone" },
             act: !w.accounts && c.running ? "web:accounts" : undefined, label: "bWebAccounts" });
  out.push({ title: "sWebPublic", status: w.public_url ? "ok" : "info", optional: true,
             text: w.public_url ? { key: "webPublicOn", vars: { url: w.public_url } } : { key: "webPublicOff" },
             act: linux && w.accounts ? "step:webpublic" : undefined, label: w.public_url ? "bChange" : "bWebPublic" });
  const next = out.find((s) => !s.optional && s.status !== "ok");
  if (next) next.next = true;
  return out;
}

/** Every step needed is done (the optional ones are reminders). */
export function allSet(list: Step[]): boolean {
  return list.every((s) => s.optional || s.status === "ok");
}

export function size(n: number): string {
  return n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`;
}

/** How long ago, in the page's language: "3 h", "2 kun". */
export function ago(sec: number | null | undefined, lang: Lang): string {
  if (sec == null) return "?";
  const units: [string, number][] = lang === "uz" ? [["kun", 86400], ["soat", 3600], ["daqiqa", 60]]
    : [["d", 86400], ["h", 3600], ["min", 60]];
  for (const [name, n] of units) if (sec >= n || n === 60) return `${Math.floor(sec / n)} ${name}`;
  return "?";
}

/** The backups line: off, none yet, failed, or the last one and how many are kept. */
export function backupLine(b: Backup | undefined, lang: Lang): Said {
  if (!b || b.state === "off") return { key: "bkOff" };
  if (b.state === "none") return { key: "bkNone" };
  if (b.state === "failed") return { key: "bkFailed", vars: { error: b.error || "?" } };
  return { key: "bkOk", vars: { ago: ago(b.ago, lang), n: b.n ?? 0 } };
}
