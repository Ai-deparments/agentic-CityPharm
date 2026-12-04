/* What the server answers for the Groups view (agentco/apps/pages/services/groups.py, through
   agentco/apps/pages/views/groups.py): the Telegram groups the company's bots were added to, whether the bot may answer
   in each and with which department, and what the approve dialog offers. Times are ISO text with an offset (Python's
   isoformat), or "" when not known. */

export type GrStatus = "pending" | "approved" | "blocked" | "left";

/** One group, as one bot sees it. */
export interface GrGroup {
  key: string;                        // "<front>:<chat>"
  chat: string;                       // Telegram's chat id, as text
  front: string;                      // the bot that was added to it
  front_label: string;
  title: string;                      // "" when Telegram gave none: "Group <chat>"
  status: GrStatus;
  source: "groups" | "setup";         // "setup": linked in the terminal setup (company.yaml telegram_chat)
  department: string | null;          // the department it was approved for (kept while pending again or blocked)
  department_name: string;            // in the page's language (?lang=); "" when there is none
  agent: string | null;               // the agent who answers instead of the department's head
  agent_name: string;                 // "Recruiter · Rauf"; "" when there is none
  added_by: string;                   // who added the bot, as the server writes it; "" when not known
  added_at: string;
  features: Record<string, boolean>;  // each feature the page offers (GroupsPage.features): switched on here or not
}

/** A feature an installed package offers a group (company.yaml groups: features:): what its chat commands do there,
 *  e.g. attendance by check-in. */
export interface GrFeature {
  id: string;                         // "attendance"
  name: string;                       // in the page's language (?lang=): "Attendance"
  package: string;                    // the package that brings it
}

export interface GrDepartment {
  id: string;
  name: string;                       // in the page's language (?lang=)
  agents: { id: string; name: string; persona: string }[];
}

/** A Telegram bot of the company, and the departments it can reach (a group can work only with one of these). */
export interface GrFront {
  id: string;
  label: string;
  departments: string[];
}

/** GET /api/groups, and `page` in every change's answer. */
export interface GroupsPage {
  groups: GrGroup[];                  // pending first (newest first), then approved, blocked, left
  departments: GrDepartment[];        // installed
  fronts: GrFront[];
  features: GrFeature[];              // what the installed packages offer; [] when none does
  counts: Record<GrStatus, number>;
}

/** POST /api/groups/<action>: the server's sentence (in ?lang=) and the page after the change. */
export interface GrDone {
  message: string;
  page: GroupsPage;
  told?: boolean;                     // approve: the group was told in Telegram
  left?: boolean;                     // block: the bot left the group
  feature?: string;                   // feature: which one …
  on?: boolean;                       // … and whether it is on now
}

/** POST /api/groups/<action>. */
export type GrAction = "approve" | "block" | "unblock" | "remove" | "feature";

/** The view sends a change in the page's language and takes its answer (the page after it, the server's sentence);
 *  it throws the refusal. */
export type GrSend = (action: GrAction, body: object) => Promise<void>;
