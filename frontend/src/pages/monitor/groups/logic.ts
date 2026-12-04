/* The Groups view's reckoning, as plain functions: what a group is called, what its status chip says, what the bot
   chip and the "Answers:" chip say, which departments a group's bot offers in the approve dialog, what that dialog
   starts with and what it sends. */
import { fill } from "../../../lib/i18n";
import type { Format } from "../format";
import type { MonitorKey, MonitorTexts } from "../texts";
import type { GrDepartment, GrGroup, GroupsPage, GrStatus } from "./types";

/** A group's name: its Telegram title, else "Group -1001…". */
export function groupName(g: GrGroup, t: MonitorTexts): string {
  return g.title.trim() || fill(t.grUntitled, { chat: g.chat });
}

/** The status chip's words and its colour (chip + modifier): waiting is amber, approved green, blocked red, a group
 *  the bot was removed from grey. */
export const STATUS: Record<GrStatus, { text: MonitorKey; cls: string }> = {
  pending: { text: "grPending", cls: "chip appr" },
  approved: { text: "grApproved", cls: "chip ok" },
  blocked: { text: "grBlocked", cls: "chip off" },
  left: { text: "grLeft", cls: "chip" },
};

/** Whether a row names its bot: not when the company has this one bot only. */
export function showsBot(g: GrGroup, page: GroupsPage): boolean {
  return !(page.fronts.length === 1 && page.fronts[0].id === g.front);
}

/** An agent as the dialog lists it: "Recruiter · Rauf". */
export function agentLabel(a: GrDepartment["agents"][number]): string {
  return a.name + (a.persona ? ` · ${a.persona}` : "");
}

/** Who answers in an approved group: the department, and the agent bound instead of its head. The server's names, or
 *  the ids when it sent none. */
export function answersText(g: GrGroup, t: MonitorTexts): string {
  const dept = g.department_name || g.department || "";
  const agent = g.agent ? g.agent_name || g.agent : "";
  return fill(t.grAnswers, { who: [dept, agent].filter(Boolean).join(" · ") });
}

/** "Added by Otabek (@otabek) · 111, 5 min ago"; only what is known; "" when nothing is. */
export function addedText(g: GrGroup, t: MonitorTexts, f: Format): string {
  if (g.added_by && g.added_at) return fill(t.grAddedBy, { who: g.added_by, ago: f.ago(g.added_at) });
  if (g.added_at) return fill(t.grAddedAgo, { ago: f.ago(g.added_at) });
  if (g.added_by) return fill(t.grAddedByOnly, { who: g.added_by });
  return "";
}

/** The departments a group's bot can reach, in the company's order (the page's departments). A bot the page does not
 *  list offers none. */
export function offered(page: GroupsPage, front: string): GrDepartment[] {
  const reach = page.fronts.find((fr) => fr.id === front)?.departments ?? [];
  return page.departments.filter((d) => reach.includes(d.id));
}

/** Whether the dialog asks who answers: only for a department with more than one agent (with one, its head is the
 *  only one there is). */
export function choosesAgent(d: GrDepartment | undefined): boolean {
  return Boolean(d && d.agents.length > 1);
}

/** What the approve dialog holds: the department picked, and the agent picked in it (null: its head). */
export interface Pick {
  dept: string | null;
  agent: string | null;
}

/** The dialog as it opens: the group's department when its bot still offers it (a group approved before, or waiting
 *  again with one remembered), and its agent when that department lists it. */
export function firstPick(g: GrGroup, page: GroupsPage): Pick {
  const dept = offered(page, g.front).find((d) => d.id === g.department);
  if (!dept) return { dept: null, agent: null };
  const agent = choosesAgent(dept) && dept.agents.some((a) => a.id === g.agent) ? g.agent : null;
  return { dept: dept.id, agent };
}

/** Another department picked: no agent picked in it yet. */
export function pickDept(id: string): Pick {
  return { dept: id, agent: null };
}

export interface ApproveBody {
  chat: string;
  front: string;
  department: string;
  agent: string | null;
}

/** What the approve dialog sends: the group, the department picked (one its bot offers), and the agent picked only
 *  when the dialog showed the choice. Throws `needDept` when no department is picked. */
export function approveBody(g: GrGroup, pick: Pick, page: GroupsPage, needDept: string): ApproveBody {
  const dept = offered(page, g.front).find((d) => d.id === pick.dept);
  if (!dept) throw new Error(needDept);
  const agent = choosesAgent(dept) && dept.agents.some((a) => a.id === pick.agent) ? pick.agent : null;
  return { chat: g.chat, front: g.front, department: dept.id, agent };
}
