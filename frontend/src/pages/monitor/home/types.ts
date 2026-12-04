/* What the owner's business page answers (agentco/apps/pages/views/business.py, docs/business-home.md). */

export interface Compare {
  state: "up" | "down" | "flat" | "none";   // none: no point a week ago / no close yesterday (grey)
  good: boolean | null;                     // the change is the good way (null: flat, or no good way)
  pct: number | null;
  against: "same_time_last_week" | "yesterday_close" | "none";
}

export interface Card {
  id: string;
  name: string;
  unit: "money" | "count" | "text";
  main: number;
  currency: string | null;
  others: Record<string, number>;
  compare: Compare;
  stale_since: string | null;               // the last good reading's time, when the last collection failed
  at: string;
}

export interface BusinessPage {
  empty: boolean;
  top: Card[];
  attention: Card[];
  second: Card[];
  available: { id: string; name: string }[];
  hidden: string[];                         // what this account's layout hides (the Customize dialog)
  added: string[];                          // what it added to the second row
  waiting: { id: string; name: string }[];  // the company's blocks with nothing to show now
  as_of: string;
}

export interface BlockDetail {
  card: Card;
  breakdown: { label: string; value: number | string | Record<string, number> | null }[];
  today: { at: string; value: number }[];
  days: { date: string; value: number }[];
  source: string;
  at: string;
}

export interface LayoutEntry {
  id: string;
  hidden: boolean;
  added?: boolean;
}

/** GET /api/business/provider: whether the AI staff's model provider is connected (the page's "heart"). */
export type ProviderStatus = {
  connected: boolean;
  provider: "subscription" | "api";
  via?: "login" | "token" | "api";   // how: the subscription's sign-in on this server, its setup token, or an API key
  since: string | null;
  code?: string;
  needs?: string;               // "limit": signed in, but the usage limit is reached
  resets?: string | null;       // when the limit resets (ISO), when the provider said
  resets_text?: string | null;  // … or its own words for it ("3pm (Asia/Tashkent)")
};
