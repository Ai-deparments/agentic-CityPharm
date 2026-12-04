/* What GET /api/monitor/item answers for one question in full (agentco/apps/pages/services/monitor.py Monitor.item): the card's fields
   plus the answers, the run tree, its audit events, the models' usage, the approvals and the person's identities; and
   what GET /api/monitor/context answers (the messages before it in its conversation). Times are ISO text with an
   offset; an audit or approval time the server could not read is null. */
import type { Card } from "../types";

export interface DetailAnswer {
  id: number;
  at: string;
  text: string;
  status: string;                          // "sent" | "undelivered"
  error: string | null;
  media: unknown;                          // what went with it: [{kind, url}, …] or null
}

export interface DetailRun {
  id: number;
  parent: number | null;
  agent: string;
  kind: string;                            // question | delegation | schedule | followup | console
  status: string;                          // running | done | refused | stopped | failed | interrupted
  task: string | null;                     // a delegation's task (≤ 1500 characters)
  started: string;
  finished: string | null;
  steps: number;
  input_tokens: number;
  output_tokens: number;
  cost: number;
  error: string | null;
}

/** An audit row of the run tree: a tool call (name, error, demo, its input as JSON text) or another kind with its
 *  detail (strings cut to 1200 characters, lists to 20 items). */
export interface DetailEvent {
  id: number;
  at: string | null;
  run: number | null;
  agent: string | null;
  kind: string | null;
  name?: string;
  error?: boolean;
  demo?: boolean;
  input?: string;
  detail?: Record<string, unknown>;
}

export interface ModelUse {
  model: string | null;
  calls: number;
  input: number;
  output: number;
  cache_read: number;
  cache_write: number;
  cost: number;
}

export interface Approval {
  id: number;
  agent: string | null;
  approver: string | null;
  action: string | null;
  reason: string | null;
  status: string | null;                   // pending | approved | rejected | expired | done | running | failed | …
  decided_by: string | null;
  at: string | null;
  decided_at: string | null;
}

export interface DetailItem extends Card {
  answers: DetailAnswer[];
  conversation: number | null;
  identities: { channel: string; username: string | null }[];
  runs: DetailRun[];
  events: DetailEvent[];
  models: ModelUse[];
  approval_list: Approval[];
}

export interface EarlierMessage {
  id: number;
  at: string;
  direction: "in" | "out";
  status: string;
  text: string;
  sender: string | null;                   // the person's name; null for an answer
}
