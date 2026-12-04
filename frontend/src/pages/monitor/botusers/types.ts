/* What the server answers for the Bot users view (agentco/apps/pages/services/people.py BotUsers.overview, through
   agentco/apps/pages/views/people.py): who wrote to the company's bots in a private chat, who may use them, and what
   the dialogs offer. Times are ISO text with an offset (Python's isoformat). */

/** A person's can_ask as the page shows and edits it (apps/pages/services/people.py _ask). */
export interface BuAsk {
  everyone: boolean;                  // "*" (or a word for everyone), or can_ask not set at all
  unset: boolean;                     // can_ask is not set in company.yaml: "Everyone (not set yet)"
  departments: string[];              // installed department ids named in can_ask
  agents: string[];                   // base agent ids ("dept.agent", no "#copy")
  unknown: string[];                  // items that match nothing installed (the running company ignores them)
}

/** The Telegram account's side of a row (apps/pages/services/people.py account()): empty for a member who never wrote. */
export interface BuAccount {
  username: string | null;            // without "@"
  tg_name: string;                    // Telegram first and last name; "" when there is no contact
  front: string | null;               // the bot they last wrote to
  front_label: string;                // that bot's label; "" when there is no contact
  messages: number;
  first_seen: string | null;
  last_seen: string | null;
  language?: string | null;           // absent for a member with no contact row
}

/** Someone in company.yaml `people:`. */
export interface BuMember extends BuAccount {
  key: string;                        // String(telegram_id), or the person's name when they have none
  telegram_id: number | null;
  name: string;
  role: string;
  owner: boolean;
  ask: BuAsk;
  fronts: string[] | null;            // null: every bot for members
  approver_for: string[];             // departments or single agents ("marketing.ads"), as company.yaml has it
  auto_approve?: string[];            // of those, what runs without the Approve button when they ask ("*" = all)
  roles?: string[];                   // company.yaml `roles:` ids they hold (the Roles page)
  source?: "people" | "staff";        // staff: no `people:` entry, access through roles given on the Staff page
}

/** Someone who wrote and has no access: waiting, or hidden ("not ours"). */
export interface BuContact extends BuAccount {
  key: string;                        // String(telegram_id)
  telegram_id: number;
  same_name: boolean;                 // their Telegram name is someone else's too
  hidden_at: string | null;
  hidden_by: string | null;
}

export type BuRow = BuMember | BuContact;

export interface BuDepartment {
  id: string;
  name: string;                       // in the page's language (?lang=)
  agents: { id: string; name: string; persona: string }[];
}

export interface BuFront {
  id: string;
  label: string;
  type: string | null;
}

/** GET /api/people, and `page` in every change's answer. */
export interface BotUsersPage {
  waiting: BuContact[];               // newest first
  members: BuMember[];                // the owner first, then by name
  hidden: BuContact[];                // newest first
  departments: BuDepartment[];        // installed
  fronts: BuFront[];                  // only the bots for members
  roles?: { id: string; name: string }[];   // the company's roles (name in ?lang=); none: the dialogs offer none
  counts: { waiting: number; members: number; hidden: number };
  can_owner?: boolean;                // this dashboard account may change the owner in the bots (people.owner: the owner's)
}

/** POST /api/people/<action>: the server's sentence (in ?lang=) and the page after the change. */
export interface BuDone {
  message: string;
  page: BotUsersPage;
}

export const TABS = ["waiting", "members", "hidden"] as const;
export type BuTab = (typeof TABS)[number];

/** POST /api/people/<action> (auto: only what runs without the button; the owner too). */
/** owner: POST /api/people/owner, the owner in the bots becomes another account (people.owner). */
export type BuAction = "grant" | "change" | "auto" | "remove" | "hide" | "show" | "owner";

/** The view sends a change in the page's language and takes its answer (the page after it, the server's sentence);
 *  it throws the refusal. */
export type BuSend = (action: BuAction, body: object) => Promise<void>;
