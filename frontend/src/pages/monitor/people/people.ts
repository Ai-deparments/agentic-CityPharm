/* The People view's data (GET /api/monitor/people?range=…, agentco/apps/pages/services/monitor.py Monitor.people) and what the view
   does with it before drawing: the search, the three orders, a card's second line. */
import type { MonitorTexts } from "../texts";

export interface PeopleResponse {
  range: "today" | "7d" | "30d";
  since: string;
  /** Server order: questions, then the last message, then the name. */
  people: PersonRow[];
}

export interface PersonRow {
  /** null: a company.yaml member who has never written (their card cannot be clicked). */
  id: number | null;
  name: string;
  kind: "member" | "guest" | "app";
  member: string | null;
  role: string;
  owner: boolean;
  /** Questions in the range, refused ones apart. */
  questions: number;
  refused: number;
  failed: number;
  flagged: number;
  cost: number;
  /** Their last message ever (not only in the range). */
  last_at: string | null;
  since: string | null;
  /** Department id → questions in the range. */
  departments: Record<string, number>;
  identities: { channel: string; username: string | null }[];
}

export type PeopleSort = "active" | "recent" | "name";
export const SORTS: PeopleSort[] = ["active", "recent", "name"];

/** Text compared without case, and with every apostrophe as one: Uzbek names are typed with o' as often as o‘. */
export function fold(text: string): string {
  return text.toLowerCase().replace(/[‘’ʻʼ`´']/g, "'");
}

/** The people whose name, role or @username has the words typed. */
export function findPeople(people: PersonRow[], typed: string): PersonRow[] {
  const q = fold(typed.trim());
  if (!q) return people;
  return people.filter((p) => {
    const names = (p.identities || []).map((x) => (x.username ? `@${x.username}` : "")).join(" ");
    return fold(`${p.name} ${p.role} ${names}`).includes(q);
  });
}

/** When they last wrote, in ms (0 for never). */
function lastAt(p: PersonRow): number {
  return (p.last_at && Date.parse(p.last_at)) || 0;
}

const ORDERS: Record<PeopleSort, (a: PersonRow, b: PersonRow) => number> = {
  active: (a, b) => b.questions - a.questions || lastAt(b) - lastAt(a),
  recent: (a, b) => lastAt(b) - lastAt(a),
  name: (a, b) => a.name.localeCompare(b.name),
};

/** In that order; ties keep the server's order. */
export function sortPeople(people: PersonRow[], sort: PeopleSort): PersonRow[] {
  return people.slice().sort(ORDERS[sort]);
}

/** Active in the range: asked something (a refused question counts). */
export function isActive(p: PersonRow): boolean {
  return Boolean(p.questions || p.refused);
}

/** The line under the name: role · @telegram username · Guest/App; "Member" when there is none of them. */
export function subLine(p: PersonRow, t: MonitorTexts): string {
  const tg = (p.identities || []).find((x) => x.channel === "telegram");
  const sub = [p.role, tg && tg.username ? `@${tg.username}` : "", p.kind !== "member" ? t[p.kind] : ""]
    .filter(Boolean).join(" · ");
  return sub || t.member;
}
