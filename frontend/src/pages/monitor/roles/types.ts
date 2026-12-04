/* What the server answers for the Roles view (agentco/apps/pages/services/roles.py Roles.overview, through
   agentco/apps/pages/views/roles.py): the roles the company made (company.yaml `roles:`), what each gives, how many
   hold each, and what the dialog offers. */
import type { BuAsk, BuDepartment } from "../botusers/types";

export interface RoleNames {
  en: string;
  uz: string;
}

export interface Role {
  id: string;                          // made from its name once, never changed
  name: RoleNames;
  label: string;                       // in the page's language (?lang=)
  ask: BuAsk;                          // whom its holders may ask: everyone, departments and agents, or nobody
  approver_for: string[];              // department ids, or ["*"] for every department
  features: string[];                  // the installed packages' features it gives (one no longer offered stays listed)
  holders: { staff: number | null; people: number };   // staff: null when the database could not say
}

/** A feature an installed package offers (attendance …). */
export interface RoleFeature {
  id: string;
  name: string;                        // in ?lang=
  package: string;
}

/** One of the usual roles offered while the company has none. */
export interface StarterRole {
  id: string;
  name: RoleNames;
  label: string;
  everyone: boolean;                   // may ask everyone
  approvals: boolean;                  // decides approvals
  features: string[];
}

/** GET /api/roles, and `page` in every change's answer. */
export interface RolesPage {
  roles: Role[];
  departments: BuDepartment[];         // installed, with their agents (as Bot users lists them)
  features: RoleFeature[];
  starter: StarterRole[];              // [] once the company has roles
  counts: { roles: number };
  staff_counted: boolean;
}

/** POST /api/roles/<action>: the server's sentence (in ?lang=) and the page after the change. */
export interface RoDone {
  message: string;
  page: RolesPage;
}

export type RoAction = "save" | "remove" | "starter";

/** The view sends a change and takes its answer; it throws the refusal. */
export type RoSend = (action: RoAction, body: object) => Promise<void>;
