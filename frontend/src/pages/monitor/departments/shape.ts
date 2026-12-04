/* What the server answered is checked before the page draws it. lib/api reads a 200 whose body is not JSON (a proxy's
   own page, say) as {}, and a page drawn from that would throw while rendering and, with no error boundary above the
   views, blank the whole monitor. The old page threw inside loadOrg or returned early in renderOrg and kept what it
   showed; here such an answer is a failed reading (the banner) or a failed Apply (a red note). Only what the page
   walks through or prints as an element is checked: the lists, the ids, the names and the totals. */
import type { OrgApplied, OrgPage } from "./types";

type Obj = Record<string, unknown>;

const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);

/** A text the page prints as an element (an object there would throw). */
const isText = (v: unknown) => typeof v === "string" || typeof v === "number";

/** Absent, or a list (an agent's systems). */
const isListOrNone = (v: unknown) => v === undefined || v === null || Array.isArray(v);

function isAgent(a: unknown): boolean {
  return isObj(a) && typeof a.id === "string" && isText(a.name) && (a.role == null || isText(a.role)) && isListOrNone(a.needs);
}

function isDept(d: unknown): boolean {
  return isObj(d) && typeof d.id === "string" && isText(d.name) && Array.isArray(d.agents) && d.agents.every(isAgent);
}

/** GET /api/data/departments: a page the view can draw. */
export function isOrgPage(v: unknown): v is OrgPage {
  return isObj(v) && isObj(v.total) && Array.isArray(v.departments) && v.departments.every(isDept);
}

/** POST /api/data/departments/apply: its sentence and the page after it. */
export function isOrgApplied(v: unknown): v is OrgApplied {
  return isObj(v) && typeof v.message === "string" && isOrgPage(v.page);
}
