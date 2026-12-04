/* What the server answers for the Staff view (agentco/apps/pages/services/staff.py, through
   agentco/apps/pages/views/staff.py): the company's own staff list, its branches, and what an import would do. Dates
   are YYYY-MM-DD; moments are ISO text with an offset (Python's isoformat). */

export type StStatus = "active" | "left";

/** Working hours of one person (check-in counts lateness from them); null: the company's default. */
export interface StSchedule {
  start: string;                      // "09:00"
  end: string;                        // "18:00"
  days_off: string[];                 // mon tue wed thu fri sat sun
}

/** New hours from a later day (shown as upcoming until then; it can be cancelled). */
export interface StHoursNext {
  from: string;                       // YYYY-MM-DD
  schedule: StSchedule | null;        // null: back to the company's hours
  by: string;                         // who set it: "web:<user>", "agent:hr.head approval #12"
}

/** Hours a person had before (newest first): from a day (null: from the start) until a day. */
export interface StHoursBefore {
  from: string | null;
  until: string | null;
  schedule: StSchedule | null;
  by: string;
}

/** The bot's languages (their own names are shown, as in Telegram's /til). */
export type StLang = "uz" | "ru" | "en";
export const BOT_LANGUAGES: { id: StLang; name: string }[] = [
  { id: "uz", name: "O‘zbekcha" }, { id: "ru", name: "Русский" }, { id: "en", name: "English" },
];

/** One person on the list. Never their Telegram id: only whether an account is bound, and its name as Telegram showed it. */
export interface StEmployee {
  id: number;
  full_name: string;
  position: string;
  department: string | null;          // company.yaml department id
  department_name: string;            // in the page's language (?lang=); the id when it is not installed; "" when none
  branch: string | null;              // company.yaml branch id
  branch_name: string;
  phone: string | null;               // "+998901234567": HR's, never the agents'
  start_date: string | null;
  end_date: string | null;
  status: StStatus;
  bound: boolean;                     // a Telegram account is bound to them
  telegram_name: string;              // "Aziz (@aziz_k)": as Telegram showed it when they bound it; "" when not bound
  invited: boolean;                   // an invite link is open (not expired)
  invite_expires: string | null;
  schedule: StSchedule | null;       // the hours in force today
  schedule_since?: string | null;     // the day today's hours began (null: always, or none of their own)
  hours_next?: StHoursNext[];         // changes ahead, the earliest first
  hours_before?: StHoursBefore[];     // earlier hours, newest first
  language?: StLang | null;           // the bot's language for them (/til, or set here); null: the company's
  notes: string;
  updated_at: string;
  roles?: string[];                   // company.yaml `roles:` ids they hold (the Roles page): what they may do in the bots
}

/** A branch (company.yaml `branches:`, or a name in `company.locations`). */
export interface StBranch {
  id: string;
  name: string;
  address: string;
  lat: number | null;
  lon: number | null;
  radius_m: number;
  active: boolean;
  source: "branches" | "locations";   // "locations": company.yaml company.locations, without an entry of its own
  employees: number;                  // people working there now
  listed: number;                     // people on the list naming it (working or not): it cannot be removed while > 0
}

/** GET /api/staff, and `page` in every change's answer. */
export interface StaffPage {
  employees: StEmployee[];            // working first, then by name
  branches: StBranch[];
  departments: { id: string; name: string }[];        // installed, in the company's order
  roles?: { id: string; name: string; features: string[] }[];   // the company's roles (name in ?lang=)
  counts: {
    total: number;
    active: number;
    left: number;
    bound: number;                    // working, with a Telegram account
    unbound: number;
    branches: Record<string, number>; // branch id ("" = none) → people working there
    departments: Record<string, number>;
  };
  agents: "real" | "demo" | "none";   // what the agents read through the staff list's connector (registry)
  invite_days: number;
  today?: string;                     // YYYY-MM-DD on the company's clock: what "from today" means
  hours_back_days?: number;           // a change of hours may be dated this far back (a correction)…
  hours_ahead_days?: number;          // … and this far ahead
}

/** POST /api/staff/<action>, /api/staff/branches/<action>: the server's sentence (in ?lang=) and the page after it. */
export interface StDone {
  message: string;
  page: StaffPage;
  employee?: StEmployee;
  link?: string;                      // invite: the one-time link, shown once
  days?: number;
  expires?: string;
}

export type StAction = "add" | "change" | "leave" | "back" | "invite" | "unbind" | "hours_cancel";
export type StBranchAction = "add" | "change" | "remove";

/** The fields an import fills (field → the column it is read from). */
export const IMPORT_FIELDS = ["full_name", "phone", "position", "department", "branch", "start_date"] as const;
export type ImportField = (typeof IMPORT_FIELDS)[number];
export type Columns = Partial<Record<ImportField, string>>;

/** What importing a file would do (or did). */
export interface ImportPlan {
  add: number;
  update: number;
  same: number;
  skipped: { row: number; name: string; why: string }[];
  skipped_count: number;
  notes: { row: number; name: string; what: string }[];
  notes_count: number;
  new_branches: string[];
  adding: { row: number; name: string }[];
  updating: { row: number; name: string; id: number; fields: string[] }[];
}

/** POST /api/staff/import/preview: the file as the dialog shows it; nothing is kept on the server. */
export interface ImportPreview {
  file: string;
  sheets: string[];
  sheet: string;
  header_row: number;
  headers: string[];                  // the columns offered (personal ones never are)
  personal: string[];                 // columns left out: ID documents, birth dates, addresses, pay …
  guess: Columns;
  columns: Columns;                   // what the plan below was made with
  rows: (string | number | null)[][]; // the first rows, under `headers`
  total: number;
  plan: ImportPlan | null;            // null while the name column is not chosen (`problem` says so)
  problem: string | null;
  code: string | null;
}

/** POST /api/staff/import/apply. */
export interface ImportDone {
  added: number;
  updated: number;
  same: number;
  skipped: number;
  skipped_rows: { row: number; name: string; why: string }[];
  new_branches: string[];
  message: string;
  page: StaffPage;
}

/** The view sends a change and takes its answer (the page after it, the server's sentence); it throws the refusal. */
export type StSend = (path: string, body: object) => Promise<StDone>;
