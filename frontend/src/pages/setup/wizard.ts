/* A wizard step on the setup page (agentco/apps/pages/services/setup.py, WebConsole): the terminal wizard's output and questions, as
   events through /api/setup/events — numbered, so a reloaded page or a dropped stream catches up from the last one it
   saw. `step` turns one event into the next state; the drawer shows `log` and asks `pending`. */

export interface DeptRow { n: number; name: string; tail: string; on: boolean }

export interface WizardEvent {
  n: number;
  kind: string;               // step, line, good, warn, bad, hint, departments, qr, ask, secret, yes, choose, answer, end
  text?: string;
  step?: number | null;
  total?: number | string | null;
  label?: string;
  key?: string;
  default?: string | boolean | number;
  required?: boolean;
  options?: string[];
  zero?: string | null;
  rows?: DeptRow[] | string[];
  url?: string;
  to?: number;
  value?: unknown;
  secret?: boolean;
  empty?: boolean;
  state?: string;
  error?: string;
}

export type Line =
  | { kind: "step"; n: number; text: string; step?: number | null; total?: number | string | null }
  | { kind: "line" | "good" | "warn" | "bad" | "hint" | "quote" | "question"; n: number; text: string }
  | { kind: "qr"; n: number; url: string; label: string; rows: string[] }
  | { kind: "you"; n: number; asked: WizardEvent | undefined; answer: WizardEvent };

export interface Wizard {
  id: string;
  action: string;
  seen: number;
  events: WizardEvent[];
  log: Line[];
  pending: WizardEvent | null;
  depts: (WizardEvent & { rows: DeptRow[] }) | null;
  ended: { state: string; error: string } | null;
}

export const QUESTIONS = new Set(["ask", "secret", "yes", "choose"]);

export function newWizard(id: string, action: string): Wizard {
  return { id, action, seen: 0, events: [], log: [], pending: null, depts: null, ended: null };
}

/** A line of the wizard's output: nothing when blank, a quote when it starts with "│" (a block it shows). */
function said(kind: "line" | "good" | "warn" | "bad" | "hint", n: number, text: unknown): Line[] {
  const s = String(text ?? "").trim();
  if (!s) return [];
  if (s.startsWith("│")) return [{ kind: "quote", n, text: s.replace(/^│\s?/, "") }];
  return [{ kind, n, text: s }];
}

export function step(w: Wizard, ev: WizardEvent): Wizard {
  if (ev.n <= w.seen || w.ended) return w;                       // seen already (a reconnect replays from `seen`)
  const next: Wizard = { ...w, seen: ev.n, events: [...w.events, ev], log: [...w.log] };
  switch (ev.kind) {
    case "step":
      next.log.push({ kind: "step", n: ev.n, text: ev.text ?? "", step: ev.step, total: ev.total });
      break;
    case "line": case "good": case "warn": case "bad": case "hint":
      next.log.push(...said(ev.kind, ev.n, ev.text));
      break;
    case "departments":
      next.depts = { ...ev, rows: (ev.rows ?? []) as DeptRow[] };
      next.log.push(...said("good", ev.n, ev.total));
      break;
    case "qr":
      next.log.push({ kind: "qr", n: ev.n, url: ev.url ?? "", label: ev.label ?? "", rows: (ev.rows ?? []) as string[] });
      break;
    case "ask": case "secret": case "yes": case "choose":
      if (ev.label && !(ev.kind === "ask" && ev.key === "org.edit")) next.log.push({ kind: "question", n: ev.n, text: ev.label });
      next.pending = ev;
      break;
    case "answer":
      next.log.push({ kind: "you", n: ev.n, asked: w.events.find((x) => x.n === ev.to), answer: ev });
      if (w.pending && w.pending.n === ev.to) next.pending = null;
      break;
    case "end":
      next.ended = { state: ev.state ?? "done", error: ev.error ?? "" };
      next.pending = null;
      break;
    default:
      break;
  }
  return next;
}

/** The words an answer is shown with (never a secret: the server does not send it back). */
export interface AnswerWords { yes: string; no: string; hidden: string; leftEmpty: string; on: string; off: string; done: string }

export function answerText(asked: WizardEvent | undefined, ev: WizardEvent, depts: DeptRow[], w: AnswerWords): string {
  if (ev.secret) return ev.empty ? w.leftEmpty : w.hidden;
  if (asked?.kind === "yes") return ev.value ? w.yes : w.no;
  if (asked?.kind === "choose") {
    return ev.value === 0 ? asked.zero || "0" : (asked.options ?? [])[Number(ev.value) - 1] ?? String(ev.value);
  }
  if (asked?.key === "org.edit") {                               // "+4 -2" → "Finance on · Sales off"
    const parts = String(ev.value ?? "").split(/\s+/).filter(Boolean).map((part) => {
      const row = depts.find((r) => r.n === Number(part.slice(1)));
      return row ? `${row.name} ${part[0] === "+" ? w.on : w.off}` : part;
    });
    return parts.length ? parts.join(" · ") : w.done;
  }
  return ev.value === "" || ev.value == null ? w.leftEmpty : String(ev.value);
}

/** The departments switched on or off in the list, as the wizard reads them: "+4 -2". */
export function deptChanges(rows: DeptRow[], checked: Record<number, boolean>): string {
  return rows.filter((r) => n(checked, r) !== r.on).map((r) => `${n(checked, r) ? "+" : "-"}${r.n}`).join(" ");
}

function n(checked: Record<number, boolean>, row: DeptRow): boolean {
  return row.n in checked ? checked[row.n] : row.on;
}
