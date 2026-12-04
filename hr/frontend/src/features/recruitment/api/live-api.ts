// «Rekruter jonli»: the snapshot (GET recruitment/live), one candidate's panel (GET recruitment/live/:id) and the live
// stream (server-sent events at /api/hr/recruitment/live/stream; hrapp/apps/hr/recruitment/yollash/live_views.py).
import { get } from "@/lib/http";

export type Sector = "talk" | "waiting" | "hr" | "invited";
export const SECTORS: readonly Sector[] = ["talk", "waiting", "hr", "invited"];

export interface LiveNode {
  id: number;
  name: string;
  job: string;
  sector: Sector;
  q: number;
  of: number;
  score: number | null;
  scoreMax: number;
  lastAt: string | null;
  online: boolean;
}

export interface FeedRow {
  kind: string;
  candidateId: number | null;
  at: string | null;
  name: string;
  q?: number;
}

export interface LiveSnapshot {
  nodes: LiveNode[];
  counts: Record<Sector, number>;
  feed: FeedRow[];
  quietMinutes: number;
  now: string;
  live: boolean;
}

export interface LiveLine {
  by: "bot" | "person" | string;
  text: string;
  at: string | null;
}

export interface LiveCard {
  id: number;
  name: string;
  job: string;
  stage: string;
  score: number | null;
  scoreMax: number;
  q: number;
  of: number;
  interview: string;
  lines: LiveLine[];
}

/** One event of the stream: `k` the kind, `c` the candidate (or null: someone before their «yes»). */
export interface LiveEvent {
  type: "live";
  k: string;
  c: number | null;
  q?: number;
  of?: number;
  at: number;
  t: string;
  way: "" | "candidate>recruiter" | "recruiter>candidate" | "recruiter>hr";
  eph: boolean;
}

export const getLive = () => get<LiveSnapshot>("recruitment/live");
export const getLiveCard = (id: number) => get<LiveCard>(`recruitment/live/${id}`);
export const STREAM_URL = "/api/hr/recruitment/live/stream";
