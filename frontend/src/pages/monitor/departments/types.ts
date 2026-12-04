/* What the Departments view reads and sends (agentco/apps/pages/services/org.py through agentco/apps/pages/views/data.py):
   GET /api/data/departments?lang= and POST /api/data/departments/apply?lang=. Names, roles and the systems' names
   come in the asked language; a director's persona and title and an agent's persona come as they are written. */

/** How an agent's system is used: real data, demo data, or no system chosen ("off" never arrives today). */
export type OrgMode = "real" | "mock" | "off" | "none";

export interface OrgNeed {
  id: string;
  name: string;
  mode: OrgMode;
}

export interface OrgAgent {
  id: string;                             // "<dept>.<agent>", never a "#copy"
  name: string;
  persona: string | null;
  role: string;
  kind: "agent" | "job";
  tier: string;                           // not shown
  copies: number;                         // in the plan with every department on; 0 when switched off
  per: "location" | "category" | null;
  on: boolean;                            // switched on, as if its department were on
  running: boolean;                       // not shown
  covered: boolean;                       // the license covers it (true when no license is checked)
  cost: number;                           // USD a month, over its copies; 0 when switched off
  needs: OrgNeed[];
}

export interface OrgDept {
  id: string;
  number: number;
  name: string;
  color: string;
  persona: string | null;                 // the director's, as written in department.yaml
  title: string | null;
  always_on: boolean;                     // leadership: never switched (the server refuses it too)
  on: boolean;
  running: boolean;                       // on under the license, with at least one agent running
  covered: boolean;
  agents: OrgAgent[];
  cost: number;                           // not shown (the page sums what is on, changes included)
}

export type OrgLicense =
  | Record<string, never>                 // this server checks no licenses
  | { state: "valid" | "grace" | "ended"; id: string; customer: string; contact: string; valid_until: string;
      stops_on: string; days_left: number }
  | { state: "missing" | "invalid"; code: string; error: string; valid_until?: undefined };

export interface OrgPage {
  departments: OrgDept[];
  license: OrgLicense;
  contact: string;                        // whom to ask for a bigger license ("" when nobody)
  total: {
    departments: number;
    agents: number;                       // counting copies
    running: number;                      // counting copies
    cost: number;
  };
}

/** The changes kept on the page until Apply: only what differs from the server, as the value wanted. */
export interface Pending {
  departments: Record<string, boolean>;
  agents: Record<string, boolean>;
}

export interface OrgApplied {
  message: string;                        // "Saved…" (+ what stays off for the license)
  restarted: boolean;
  changed: { id: string; on: boolean }[];
  license_off: string[];
  page: OrgPage;
}
