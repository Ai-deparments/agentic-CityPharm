/* What the Connections view reads and sends (agentco/apps/pages/views/data.py → agentco/apps/pages/services/data.py, the check from
   agentco/cli.py cmd_check). A key's value never comes to the page: only whether it is saved. */

/** How a system answers now: real data, demo data, switched off, real but a key is missing, real but a spreadsheet
 *  table is not chosen, or (the spreadsheet system only) no kind of question uses it yet — listed anyway, for its
 *  Google key. ("mixed" was planned; the server never sends it.) */
export type SystemState = "real" | "demo" | "off" | "keys" | "sheet" | "mixed" | "unused";

/** GET /api/data/connections?lang= */
export interface ConnectionsPage {
  systems: System[];                       // needs attention first (keys, sheet), then demo, off, real; then by name
  summary: Record<"real" | "demo" | "off" | "keys" | "sheet", number>;
  bots?: BotsInfo;                         // the Telegram bots card (agentco/apps/pages/services/bots.py)
}

/** The company's Telegram bots: its Telegram fronts (the main bot first) and the seller desk's own bot for customers.
 *  A token never comes: only whether it is set. */
export interface BotsInfo {
  bots: Bot[];
  departments: BotDepartment[];            // whom a new bot may answer as, by department
  seller: { agent: string | null; bot: boolean };   // the seller desk's agent (when installed), whether its bot is set
}

export interface Bot {
  id: string;                              // the front's id; "@seller" for the seller desk's bot
  kind: "main" | "front" | "seller";
  label: string;
  agent: string;                           // the agent who answers in it
  agent_name: string;                      // "Anvar · Seller"
  department: string;
  access: "members" | "owner" | "customers";
  set: boolean;                            // its token is in .env
  env: string;                             // the .env name of its token (never its value)
  username: string;                        // @name as Telegram gave it when it was added here ("" if not known)
}

export interface BotDepartment {
  id: string;
  name: string;
  agents: { id: string; name: string; seller: boolean }[];
}

/** POST /api/data/bots/add and /remove */
export interface BotAnswer extends ChangeAnswer {
  id: string;
  kind: "front" | "seller";
  bot?: string;
  stranded?: string[];
}

export interface System {
  id: string;
  name: string;
  status: "ready" | "mock-only" | "stub" | "planned";
  can_real: boolean;
  mode: string;
  state: SystemState;
  keys: Key[];
  missing: string[];                       // the keys not saved
  docs: string;                            // its API documentation, or ""
  notes: string;
  sheets: boolean;                         // the spreadsheet system (its tables are chosen on the Spreadsheets page)
  unmapped: string[];                      // the capabilities whose table is not chosen (translated names)
  offer?: string[];                        // an offered system nothing uses yet: what it would answer once connected
  replaces?: string[];                     // offered: the systems answering that for real now (their names)
  signin?: { signed_in: boolean };         // an account signed in to, not keys typed (a Higgsfield subscription)
  copies: string;
  personal_data: boolean;
  capabilities: Capability[];
  agents: number;
  departments: string[];
  last_check: LastCheck | null;
}

export interface Key {
  var: string;
  set: boolean;
  label: string;
  where: string;
  secret: boolean;
  example: string;
  optional?: boolean;                      // the system works without it (the spreadsheet system's Google key)
  typed?: boolean;                         // false: the sign-in makes it, nobody types it
  file?: string;                           // the key is a file's content (".json"): pasted or uploaded, several lines
  account?: string;                        // a saved Google key: its service account's e-mail (sheets are shared with it)
  problem?: string;                        // a saved Google key that is not one: why
  brands?: boolean;                        // META_BRANDS: typed on Marketing → Connections → Brands, not in this dialog
}

export interface Capability {
  id: string;
  name: string;
  others: { id: string; name: string; status: System["status"]; can_real: boolean }[];
}

export interface LastCheck {
  at: string;                              // "2026-10-08T14:03:11+0500" (time.strftime %z: no colon in the offset)
  mode: "real" | "mock";
  ok: boolean;
  passed: number;
  total: number;
}

/** POST /api/data/connections/check — also what a spreadsheet's check answers (sheets: res.report). */
export interface CheckReportData {
  connector?: string;
  mode?: "real" | "mock";
  ok: boolean;
  problem?: "" | "unknown" | "no_mode" | "missing";
  tools?: CheckTool[];
  missing?: string[];                      // only when keys are missing: the variables without a value
  tried?: boolean;
  name: string;
}

export interface CheckTool {
  capability: string;
  tool: string | null;
  ok: boolean | null;                      // null: not asked (a tool that changes data, or no data for it)
  write?: boolean;
  unavailable?: boolean;
  seconds?: number;
  rows?: number | null;
  demo?: boolean;
  sample?: unknown;
  note?: string;
  error?: string;
  brand?: string;                          // asked for one brand of several (each is asked on its own)
  probe?: boolean;                         // a key no question uses, checked by the system itself (tool = its name)
}

/** What connect and mode answer (the company restarted when it runs). */
export interface ChangeAnswer {
  message: string;
  restarted: boolean;
}

/** POST /api/data/connections/signin, step start: the link to open, good for that many minutes. */
export interface SignInStart {
  url: string;
  minutes: number;
}

/** POST /api/data/connections/keys: keys saved without changing how the system answers (the Google key); `account`:
 *  the e-mail of the service account the key belongs to. */
export interface KeysAnswer extends ChangeAnswer {
  account?: string;
}

/** What switch answers: the new system's real data when its keys are saved, else its demo. */
export interface SwitchAnswer extends ChangeAnswer {
  mode: "real" | "mock";
}
