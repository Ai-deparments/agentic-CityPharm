/* The Bot users view's reckoning, as plain functions (monitor.js buName, buMatch, renderBuList's order, buDept,
   buAskNames, buSeen, the pickers' first state and buForm): what a row is called, which rows a search shows and in
   what order, what the chips say, and what a dialog sends. */
import { fill } from "../../../lib/i18n";
import type { Format } from "../format";
import type { MonitorTexts } from "../texts";
import type { BotUsersPage, BuAccount, BuAsk, BuRow } from "./types";

/** A row's name: the company's, else the Telegram name, else "@username", else "ID 123". */
export function buName(r: BuRow, t: MonitorTexts): string {
  const name = "name" in r ? r.name : "";
  return name || r.tg_name || (r.username ? `@${r.username}` : fill(t.buId, { id: String(r.telegram_id) }));
}

/** The search's needle: small letters, without a leading "@". */
export function needle(q: string): string {
  return q.trim().toLowerCase().replace(/^@/, "");
}

/** Whether a row matches the search (its @username, Telegram name, company name, role or Telegram ID). */
export function buMatch(r: BuRow, q: string): boolean {
  const n = needle(q);
  const fields: unknown[] = [r.username, r.tg_name, "name" in r ? r.name : undefined, "role" in r ? r.role : undefined,
    r.telegram_id];
  return !n || fields.some((v) => v !== null && v !== undefined && String(v).toLowerCase().includes(n));
}

/** The rows a search shows, the exact @username or Telegram ID first (no mix-ups between people with the same name),
 *  otherwise in the server's order. The old page compared the username without lowering it ("@Aziz_K" never put
 *  Aziz_K first) and read a missing ID as "null": both fixed. */
export function shownRows<R extends BuRow>(rows: R[], q: string): R[] {
  const n = needle(q);
  const exact = (r: R) => Boolean(n) && ((r.username ?? "").toLowerCase() === n
    || (r.telegram_id !== null && r.telegram_id !== undefined && String(r.telegram_id) === n));
  return rows.filter((r) => buMatch(r, q)).sort((x, y) => Number(exact(y)) - Number(exact(x)));
}

/** The installed departments a page lists (Bot users, Roles). */
export type WithDepartments = Pick<BotUsersPage, "departments">;

/** A department's name, or its id when it is not installed. */
export function deptName(page: WithDepartments, id: string): string {
  return page.departments.find((d) => d.id === id)?.name ?? id;
}

/** Whom a member may ask, as chips: everyone, or the departments, then the agents ("Analyst · Zarina"), then what is
 *  not installed. */
export function askNames(ask: BuAsk | null | undefined, page: WithDepartments, t: MonitorTexts): string[] {
  if (!ask || ask.everyone) return [ask?.unset ? t.buEveryoneUnset : t.buEveryone];
  const names = (ask.departments ?? []).map((id) => deptName(page, id));
  for (const id of ask.agents ?? []) {
    const agent = page.departments.flatMap((d) => d.agents).find((a) => a.id === id);
    names.push(agent ? agent.name + (agent.persona ? ` · ${agent.persona}` : "") : id);
  }
  return names.concat((ask.unknown ?? []).map((x) => fill(t.buUnknownItem, { x })));
}

/** "wrote 3 times · last 5 min ago · via Main bot"; "" for someone who never wrote. */
export function seenText(r: BuAccount, t: MonitorTexts, f: Format): string {
  if (!r.last_seen) return "";
  return [
    r.messages === 1 ? t.buWrote1 : fill(t.buWrote, { n: f.num(r.messages) }),
    fill(t.buLast, { ago: f.ago(r.last_seen) }),
    r.front_label ? fill(t.buVia, { bot: r.front_label }) : "",
  ].filter(Boolean).join(" · ");
}

/** The bots' labels for a member's "Bots:" chip (an id that is not a bot for members stays as it is). */
export function frontLabels(ids: string[], page: BotUsersPage): string {
  return ids.map((id) => page.fronts.find((x) => x.id === id)?.label ?? id).join(", ");
}

/** What a dialog's pickers hold: everyone or chosen ones; the ticked departments, agents, bots and approvals
 *  (departments or single agents), and which of those approvals run without the Approve button. */
export interface Choice {
  mode: "all" | "some";
  depts: string[];
  agents: string[];
  fronts: string[];
  approve: string[];
  auto: string[];
}

/** The pickers as a dialog opens: a member's access, or nothing chosen for a new one. Every bot is ticked when the
 *  person has no restriction (null). */
export function firstChoice(ask: BuAsk, fronts: string[] | null, approve: string[], page: BotUsersPage,
  auto: string[] = []): Choice {
  return {
    mode: ask.everyone ? "all" : "some",
    depts: [...(ask.departments ?? [])],
    agents: [...(ask.agents ?? [])],
    fronts: page.fronts.filter((f) => !fronts || fronts.includes(f.id)).map((f) => f.id),
    approve: [...approve],
    auto: [...auto],
  };
}

/** A department's or an agent's name ("Targetolog · Aziz"); an id that is not installed stays as it is. */
export function scopeName(page: WithDepartments, id: string): string {
  const dept = page.departments.find((d) => d.id === id);
  if (dept) return dept.name;
  const agent = page.departments.flatMap((d) => d.agents).find((a) => a.id === id);
  return agent ? agent.name + (agent.persona ? ` · ${agent.persona}` : "") : id;
}

/** The approvals ticked, as sent: the departments, then the agents ticked one by one outside them, in page order. */
export function approvedScopes(approve: string[], page: WithDepartments): string[] {
  const depts = page.departments.filter((d) => approve.includes(d.id)).map((d) => d.id);
  const agents = page.departments.filter((d) => !depts.includes(d.id))
    .flatMap((d) => d.agents.filter((a) => approve.includes(a.id)).map((a) => a.id));
  return [...depts, ...agents];
}

/** What the "at once" boxes offer: exactly what they approve (a department, or an agent ticked alone). */
export function autoScopes(choice: Choice, page: WithDepartments): string[] {
  return approvedScopes(choice.approve, page);
}

/** A department ticked or unticked among the approvals: its agents are no longer picked one by one, and what ran at
 *  once for them follows the department. */
export function tickApproveDept(choice: Choice, page: WithDepartments, id: string, on: boolean): Choice {
  const mine = new Set(page.departments.find((d) => d.id === id)?.agents.map((a) => a.id) ?? []);
  const approve = choice.approve.filter((x) => x !== id && !mine.has(x));
  return { ...choice, approve: on ? [...approve, id] : approve, auto: choice.auto.filter((x) => x !== id && !mine.has(x)) };
}

/** A department ticked or unticked: its agents are no longer picked one by one (ticked, they show ticked and locked
 *  under it; unticked, they are all unticked). */
export function tickDept<C extends { depts: string[]; agents: string[] }>(choice: C, page: WithDepartments, id: string,
  on: boolean): C {
  const mine = new Set(page.departments.find((d) => d.id === id)?.agents.map((a) => a.id) ?? []);
  return {
    ...choice,
    depts: on ? [...choice.depts.filter((d) => d !== id), id] : choice.depts.filter((d) => d !== id),
    agents: choice.agents.filter((a) => !mine.has(a)),
  };
}

export function toggle(list: string[], id: string, on: boolean): string[] {
  return on ? (list.includes(id) ? list : [...list, id]) : list.filter((x) => x !== id);
}

/** Whether an agent's box is shown: only departments with more than one agent list theirs. */
export function listsAgents(d: BotUsersPage["departments"][number]): boolean {
  return d.agents.length > 1;
}

export interface Access {
  can_ask: "*" | string[];
  fronts: string[] | null;
  role: string;
  approver_for: string[];
  auto_approve: string[];
  roles?: string[];
}

/** What a dialog sends (buForm), in the order the boxes are shown: "*", or the ticked departments then the agents
 *  ticked one by one outside them; the bots (null: all of them, or there is no choice); the role as typed; the
 *  departments or agents they approve for, and which of those run without the button; the roles they hold, when the company has roles (`roles`: the ticked ones, in the
 *  page's order). Only what the dialog shows is sent. Throws `needAsk` when "only these" has nothing ticked and no role
 *  says whom they may ask. */
export function accessBody(choice: Choice, role: string, page: BotUsersPage, needAsk: string, roles?: string[]): Access {
  let ask: "*" | string[] = "*";
  const held = roles === undefined ? undefined : (page.roles ?? []).filter((r) => roles.includes(r.id)).map((r) => r.id);
  if (choice.mode === "some") {
    const depts = page.departments.filter((d) => choice.depts.includes(d.id)).map((d) => d.id);
    const agents = page.departments.filter((d) => listsAgents(d) && !depts.includes(d.id))
      .flatMap((d) => d.agents.filter((a) => choice.agents.includes(a.id)).map((a) => a.id));
    ask = [...depts, ...agents];
    if (!ask.length && !held?.length) throw new Error(needAsk);
  }
  const all = page.fronts;
  const picked = all.filter((f) => choice.fronts.includes(f.id)).map((f) => f.id);
  const body: Access = {
    can_ask: ask,
    fronts: all.length < 2 || picked.length === all.length ? null : picked,
    role,
    approver_for: approvedScopes(choice.approve, page),
    auto_approve: autoScopes(choice, page).filter((id) => choice.auto.includes(id)),
  };
  if (held !== undefined) body.roles = held;
  return body;
}

/** The names of the roles a member holds (an id the company no longer has stays as it is). */
export function roleNames(ids: string[] | undefined, page: Pick<BotUsersPage, "roles">): string[] {
  return (ids ?? []).map((id) => page.roles?.find((r) => r.id === id)?.name ?? id);
}

/** Which answers the view takes. monitor.js had no guard (the last answer won, so a load started before a change could
 *  land after it and bring the page back to before the change). Here each load has a number; only the newest load's
 *  answer counts (it sets or clears the banner), and its page is shown only when it is newer than the one shown: a
 *  change's page (the server's fresh overview after it) is newer than every load started before the change was sent,
 *  and older than a load started after. */
export class Loads {
  private started = 0;                                      // loads started
  private answered = 0;                                     // the newest load that has answered (or failed)
  private floor = 0;                                        // loads up to this one are older than a change's page shown

  /** A load starts: its number. */
  start(): number {
    return ++this.started;
  }

  /** Load `n` answered or failed: `newest` when no load started after it, `fresh` when its page may be shown. */
  answer(n: number): { newest: boolean; fresh: boolean } {
    if (n !== this.started) return { newest: false, fresh: false };
    this.answered = n;
    return { newest: true, fresh: n > this.floor };
  }

  /** A change is sent: what to hand to `changed` with its answer. */
  send(): number {
    return this.started;
  }

  /** The change sent at `sent` answered with its page: the loads started before it are older. Whether a load started
   *  after it is still on its way (its page, newer, will follow). */
  changed(sent: number): boolean {
    this.floor = Math.max(this.floor, sent);
    return this.started > sent && this.answered < this.started;
  }
}
