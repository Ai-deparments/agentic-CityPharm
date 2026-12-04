/* What the monitor's server answers (agentco/apps/pages/services/monitor.py through agentco/apps/pages/views/monitor.py): the shapes
   every part of the page reads. Times are ISO text with an offset (Python's isoformat), read with Date.parse. */

export type Permission =
  | "monitor.view" | "agents.ask" | "agents.manage" | "company.edit" | "settings.view" | "settings.manage"
  | "users.manage" | "people.manage" | "staff.view" | "staff.manage" | "backoffice.view" | "business.view"
  | "marketing.view" | "seller.view" | "seller.answer" | "seller.manage";

/** GET /api/monitor/meta: names, colours and the clock of the company — read once, at the start. */
export interface Meta {
  company: string;
  language: string;                       // the company's language ("uz" by default)
  timezone: string;                       // "Asia/Tashkent" by default: every date on the page is on this clock
  provider: string;                       // "claude-code" (our own tests on a subscription): no money is shown
  budget: number;
  agents: Record<string, MetaAgent>;      // by full id, "dept.agent" or "dept.agent#copy"
  departments: MetaDepartment[];          // leadership first, then by name
  menu?: string[] | null;                 // the only departments the menu lists (CATALOG_DEPARTMENTS), else all
  fronts: Record<string, { label: string; type: string }>;
  people: Record<string, { role: string; owner: boolean; approver_for: string[] }>;   // by company.yaml name
  systems: Record<string, { connector: string | null; name: string; mode: string | null }>;   // by capability
  now: string;
}

export interface MetaAgent {
  name: string;
  persona: string | null;
  role: string;
  tier: string | null;
  model: string | null;
  department: string | null;
  kind: string | null;
}

export interface MetaDepartment {
  id: string;
  name: string;
  color: string | null;
}

export interface Person {
  id: number;
  name: string;
  kind: "member" | "guest" | "app";
  member: string | null;                  // the company.yaml name (a key of meta.people) when kind is "member"
}

export interface Chat {
  kind: "private" | "group" | "api";
  title: string | null;
}

export type Source =
  | { type: "system"; calls: number; errors: number; cap: string; label: string; mode: string | null; tools: string[]; demo: boolean }
  | { type: "package"; calls: number; errors: number; cap: string; label: string; mode: null; tools: string[]; demo: boolean }
  | { type: "documents"; calls: number; errors: number; items: string[] }
  | { type: "web"; calls: number; errors: number; links: string[] }
  | { type: "memory"; calls: number; errors: number }
  | { type: "history"; calls: number; errors: number };

export type Status = "answering" | "answered" | "failed" | "refused";

/** One question as the feed shows it (GET /api/monitor/feed, the stream's item events). */
export interface Card {
  id: number;
  at: string;
  status: Status;
  error: string | null;                   // "reach" | "forbidden" | "budget" | "license" | "interrupted" | "front:…" | other
  why: string | null;                     // the run's error, when failed
  question: string;
  question_more: boolean;
  voice: boolean;
  person: Person;
  front: string;
  chat: Chat;
  agent: string;
  answer: string | null;
  answer_more: boolean;
  answer_media: boolean;
  undelivered: boolean;
  answered_at: string | null;
  seconds: number | null;
  run: number | null;
  chain: string[];
  cost: number;
  steps: number;
  sources: Source[];
  issues: string[];
  approvals: number;
  flag: string | null;                    // the reason it needs a look (an English sentence; flagText translates)
}

export interface FeedPage {
  items: Card[];
  next: number | null;
  now: string;
}

/** Work in progress (the stream's live events): a question being answered, or background work (message null). */
export interface Live {
  run: number;
  message: number | null;
  kind: "question" | "schedule" | "followup" | "console";
  agent: string;
  started: string;
  doing: { agent: string; what: "thinking" } | { agent: string; what: "tool"; tool: string; at: string | null };
  steps: { run: number; agent: string; status: string; started: string; parent: number | null }[];
}

/** GET /api/monitor/stats?range=: the KPIs and the counts under "Needs attention". */
export interface Stats {
  range: string;
  since: string;
  now: string;
  questions: number;
  answered: number;
  failed: number;
  refused: number;
  open: number;
  people: number;
  prev_questions: number | null;
  prev_people: number | null;
  p50: number | null;
  p90: number | null;
  cost: number;
  spent_today: number;
  budget: number;
  flagged: number;
  series: { key: string; n: number; bad: number }[];
  /** Each agent's own numbers for the range (only agents with something): the sidebar's departments and a
   *  department's or an agent's page add them up (org.ts). An older server sends none. */
  agents?: AgentNumbers[];
}

/** One agent's numbers for a range: the questions asked of it (refused ones apart, as in the KPIs), how they ended, the
 *  ones worth a look, and what its own model calls cost (its delegated and scheduled work included). */
export interface AgentNumbers {
  agent: string;
  questions: number;
  answered: number;
  failed: number;
  refused: number;
  flagged: number;
  cost: number;
}

/** The stream's events (GET /api/monitor/stream). */
export type StreamEvent =
  | { type: "item"; item: Card }
  | { type: "live"; live: Live[]; now?: string }
  | { type: "problem"; message: string }
  | { type: "ok" };
