/* The changes the Departments view keeps until Apply (monitor.js orgPending, deptOn, agentOn, orgSet, orgToggle), as
   pure functions over an immutable Pending: an entry exists only while the wanted value differs from the server's at
   the moment of the switch. */
import type { OrgAgent, OrgDept, OrgPage, Pending } from "./types";

export const NO_CHANGES: Pending = { departments: {}, agents: {} };

type Kind = keyof Pending;

/** The department as it will be after Apply. */
export function deptOn(p: Pending, d: OrgDept): boolean {
  return d.id in p.departments ? p.departments[d.id] : d.on;
}

/** The agent's own switch as it will be after Apply ("on when its department is on"). */
export function agentOn(p: Pending, a: OrgAgent): boolean {
  return a.id in p.agents ? p.agents[a.id] : a.on;
}

/** A change kept; back to what the server has drops it. */
export function setChange(p: Pending, kind: Kind, id: string, on: boolean, server: boolean): Pending {
  const map = { ...p[kind] };
  if (on === server) delete map[id];
  else map[id] = on;
  return { ...p, [kind]: map };
}

/** A department switched. Switched off, it also drops its agents waiting to be switched on: the server would add
 *  them after the departments and so switch the department back on (the old page showed it off and sent both). */
export function switchDept(p: Pending, d: OrgDept, on: boolean): Pending {
  let next = setChange(p, "departments", d.id, on, d.on);
  if (!on) {
    for (const a of d.agents) {
      if (next.agents[a.id] === true) next = setChange(next, "agents", a.id, a.on, a.on);
    }
  }
  return next;
}

/** An agent switched: switched on, its department comes on too (an agent runs only in a department that is on);
 *  switched off again, the department stays as it is. */
export function switchAgent(p: Pending, d: OrgDept, a: OrgAgent, on: boolean): Pending {
  let next = setChange(p, "agents", a.id, on, a.on);
  if (on && !deptOn(next, d)) next = setChange(next, "departments", d.id, true, d.on);
  return next;
}

/** How many changes wait (departments and agents). */
export function countChanges(p: Pending): number {
  return Object.keys(p.departments).length + Object.keys(p.agents).length;
}

/** Whether the department or any of its agents waits for Apply. */
export function deptPending(p: Pending, d: OrgDept): boolean {
  return d.id in p.departments || d.agents.some((a) => a.id in p.agents);
}

/** After a successful Apply: what was sent is done; a switch made while the request ran is kept (the old page lost
 *  it), unless the new page already has that value. An agent kept waiting to come on keeps its department on, as its
 *  switch did, even when the Apply has just switched that department off. */
export function afterApply(now: Pending, sent: Pending, page: OrgPage): Pending {
  const server = {
    departments: new Map(page.departments.map((d) => [d.id, d.on])),
    agents: new Map(page.departments.flatMap((d) => d.agents.map((a) => [a.id, a.on] as const))),
  };
  const keep = (kind: Kind) => Object.fromEntries(Object.entries(now[kind]).filter(([id, on]) =>
    !(id in sent[kind] && sent[kind][id] === on) && server[kind].get(id) !== on));
  let next: Pending = { departments: keep("departments"), agents: keep("agents") };
  for (const d of page.departments) {
    if (!deptOn(next, d) && d.agents.some((a) => next.agents[a.id] === true)) {
      next = setChange(next, "departments", d.id, true, d.on);
    }
  }
  return next;
}
