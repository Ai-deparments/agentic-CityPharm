/* The Roles view's reckoning, as plain functions: what a role's chips say, how many hold it, the dialog's first state
   and what it sends. */
import type { BuAsk } from "../botusers/types";
import { approvedScopes, listsAgents } from "../botusers/logic";
import type { Role, RolesPage } from "./types";

/** What the role dialog holds: whom its holders may ask (nobody, everyone, or the ticked departments and agents),
 *  approvals (every department, or the ticked ones), the features ticked. */
export interface RoleChoice {
  mode: "none" | "all" | "some";
  depts: string[];
  agents: string[];
  approveAll: boolean;
  approve: string[];
  features: string[];
}

export function firstRoleChoice(role: Role | null): RoleChoice {
  const ask: BuAsk | undefined = role?.ask;
  const some = Boolean(ask && !ask.everyone && ((ask.departments ?? []).length || (ask.agents ?? []).length));
  return {
    mode: !role ? "none" : ask?.everyone ? "all" : some ? "some" : "none",
    depts: [...(ask?.departments ?? [])],
    agents: [...(ask?.agents ?? [])],
    approveAll: Boolean(role?.approver_for.includes("*")),
    approve: (role?.approver_for ?? []).filter((d) => d !== "*"),
    features: [...(role?.features ?? [])],
  };
}

export interface RoleBody {
  id?: string;
  name: { en: string; uz: string };
  can_ask: "*" | string[];
  approver_for: string[];
  features: string[];
}

/** What the dialog sends: the names as typed; "*", the ticked departments then the agents ticked one by one outside
 *  them, or [] (nobody); ["*"] or the ticked departments; the ticked features, and those the role had that no installed
 *  package offers now (they stay). Throws `needName` without a name, `needAsk` when "only these" has nothing ticked. */
export function roleBody(choice: RoleChoice, names: { en: string; uz: string }, page: RolesPage, role: Role | null,
                         needName: string, needAsk: string): RoleBody {
  const en = names.en.trim();
  const uz = names.uz.trim();
  if (!en && !uz) throw new Error(needName);
  let ask: "*" | string[] = [];
  if (choice.mode === "all") ask = "*";
  if (choice.mode === "some") {
    const depts = page.departments.filter((d) => choice.depts.includes(d.id)).map((d) => d.id);
    const agents = page.departments.filter((d) => listsAgents(d) && !depts.includes(d.id))
      .flatMap((d) => d.agents.filter((a) => choice.agents.includes(a.id)).map((a) => a.id));
    ask = [...depts, ...agents];
    if (!ask.length) throw new Error(needAsk);
  }
  const offered = new Set(page.features.map((f) => f.id));
  const body: RoleBody = {
    name: { en: en || uz, uz: uz || en },
    can_ask: ask,
    approver_for: choice.approveAll ? ["*"] : approvedScopes(choice.approve, page),
    features: [...page.features.filter((f) => choice.features.includes(f.id)).map((f) => f.id),
      ...(role?.features ?? []).filter((f) => !offered.has(f) && choice.features.includes(f))],
  };
  if (role) body.id = role.id;
  return body;
}

/** How many hold a role (the staff list and Bot users together); null when the staff list could not be counted. */
export function heldBy(role: Role): number | null {
  return role.holders.staff === null ? null : role.holders.staff + role.holders.people;
}

/** A feature's name, or its id when no installed package offers it now. */
export function featureName(page: RolesPage, id: string): string | null {
  return page.features.find((f) => f.id === id)?.name ?? null;
}
