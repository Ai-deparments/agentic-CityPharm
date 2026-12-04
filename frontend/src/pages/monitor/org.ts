/* The company by department, as the owner reads it: which AI staff each department has (in the company's order), how
   each is named, the range's numbers added up per agent and per department (the KPIs' `agents`, from the server), and
   the addresses of a department's and an agent's page (#live?dept=… / #live?agent=…). The sidebar (Nav.tsx), the
   department and agent card (live/Summary.tsx) and the Live view's tabs and work in progress read it. */
import { useMemo } from "react";
import { useMonitor } from "./context";
import { hue } from "./format";
import { NO_FILTERS, routeString, type Filters, type Range } from "./route";
import type { AgentNumbers, Meta, MetaDepartment, Stats } from "./types";

export type Numbers = Omit<AgentNumbers, "agent">;

export const ZERO: Numbers = { questions: 0, answered: 0, failed: 0, refused: 0, flagged: 0, cost: 0 };

/** The department an agent is in: the company's word for it, else the start of its id ("hr.head#2" → "hr"), as the
 *  feed's department filter reads it. */
export function deptOfAgent(meta: Meta | null, id: string): string {
  return meta?.agents[id]?.department || String(id).split(".")[0];
}

/** A department's AI staff, in the company's order. */
export function agentsOf(meta: Meta | null, dept: string): string[] {
  return meta ? Object.keys(meta.agents).filter((id) => deptOfAgent(meta, id) === dept) : [];
}

/** A department's colour: its own, or one made from its id (always the same). */
export function deptColour(d: Pick<MetaDepartment, "id" | "color">): string {
  return d.color || hue(d.id);
}

/** How an agent is named in the sidebar and on its department's page: its persona and role ("Rauf" · "Finds and
 *  screens candidates…"), or its name alone. A copy adds what it is for ("· qadoq"). */
export function agentLabel(meta: Meta | null, id: string): { main: string; sub: string } {
  const a = meta?.agents[id];
  const copy = String(id).includes("#") ? ` · ${String(id).split("#")[1]}` : "";
  if (!a) return { main: id, sub: "" };
  if (a.persona) return { main: a.persona + copy, sub: a.role || a.name };
  return { main: a.name + copy, sub: "" };
}

export interface OrgNumbers {
  agents: Map<string, Numbers>;
  depts: Map<string, Numbers>;
  /** The server sent the agents' numbers (an older one sends none: counts are unknown, not zero). */
  known: boolean;
}

function add(a: Numbers, b: Numbers): Numbers {
  return {
    questions: a.questions + (b.questions || 0), answered: a.answered + (b.answered || 0), failed: a.failed + (b.failed || 0),
    refused: a.refused + (b.refused || 0), flagged: a.flagged + (b.flagged || 0), cost: a.cost + (Number(b.cost) || 0),
  };
}

/** The range's numbers per agent and per department. An agent the company no longer has still counts for the
 *  department its id names. */
export function orgNumbers(meta: Meta | null, stats: Stats | null): OrgNumbers {
  const agents = new Map<string, Numbers>();
  const depts = new Map<string, Numbers>();
  for (const { agent, ...n } of stats?.agents ?? []) {
    agents.set(agent, add(agents.get(agent) ?? ZERO, n));
    const d = deptOfAgent(meta, agent);
    depts.set(d, add(depts.get(d) ?? ZERO, n));
  }
  return { agents, depts, known: Array.isArray(stats?.agents) };
}

/** orgNumbers for the page's company and KPIs, worked out again only when either changes. */
export function useOrgNumbers(): OrgNumbers {
  const { meta, stats } = useMonitor();
  return useMemo(() => orgNumbers(meta, stats), [meta, stats]);
}

/** Whether an agent's work belongs on the page shown: the agent's page, its department's, or Overview (every agent). */
export function inScope(meta: Meta | null, filters: Pick<Filters, "dept" | "agent">, agent: string): boolean {
  if (filters.agent) return agent === filters.agent;
  if (filters.dept) return deptOfAgent(meta, agent) === filters.dept;
  return true;
}

/** A department's page and an agent's page: Live with only that filter, in the range shown. */
export function deptHref(dept: string, range: Range): string {
  return routeString({ view: "live", filters: { ...NO_FILTERS, dept }, range, item: null });
}

export function agentHref(agent: string, range: Range): string {
  return routeString({ view: "live", filters: { ...NO_FILTERS, agent }, range, item: null });
}
