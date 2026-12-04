/* What the Marketing pages' server answers (agentco/apps/pages/services/marketing.py), one brand at a time. Times are
   ISO text with an offset; a day is "YYYY-MM-DD"; a Direct message's `at` is on the company's clock already. */

export type MkPeriodKey = "7d" | "30d";

export interface MkSync {
  source: string;
  last_run_at: string | null;
  last_ok_at: string | null;
  ok: boolean | null;
  error: string | null;
  counts?: { brands: number; read: number; posts: number; threads: number; rivals?: number; failed: string[];
    demo?: boolean } | null;
}

export interface Audience {
  age?: [string, number][];
  gender?: [string, number][];
  city?: [string, number][];
  unit?: string;
}

export interface Tiles {
  followers: number | null;
  account: string;
  new_followers: number | null;
  reach: number | null;
  views: number | null;
  avg_likes: number | null;
  posts: number;
  reels_watch: number | null;
  reels: number;
  video_views?: number | null;
  videos?: number;
  engagement_pct?: number | null;
}

/** A post with every number Instagram gives (the table under the lists). */
export interface AdSums {
  spend: number;
  impressions: number;
  clicks: number;
  leads: number;
  conversations: number;
  video_views: number;
  people: number;
  cost_per_lead: number | null;
  cost_per_conversation: number | null;
  cost_per_person: number | null;
  ctr_pct: number | null;
  active?: number;
}

export interface CampaignRow {
  id: string;
  name: string;
  status: string;
  goal: string;
  result_type: string;
  daily_budget: number | null;
  ends: string | null;
  spend: number;
  results: number;
  cost_per_result: number | null;
  leads: number;
  conversations: number;
  cost_per_lead: number | null;
  cost_per_conversation: number | null;
  clicks: number;
  ctr_pct: number | null;
  frequency: number | null;
  video_views: number;
  warnings: string[];
  read_at: string;
}

/** The brand's ad account as the runtime keeps it (meta-ads, every hour); `brand` null = nothing kept yet. */
export interface AdsBlock {
  sync: MkSync | null;
  brand: string | null;
  own?: boolean;
  currency?: string;
  totals?: AdSums;
  previous?: AdSums | null;
  days?: { day: string; spend: number; leads: number; conversations: number; clicks: number }[];
  campaigns?: CampaignRow[];
}

export interface Point {
  day: string;
  value: number;
  measured?: boolean;
}

export interface BarItem {
  date: string;
  caption: string;
  link: string | null;
  value: number;
}

export interface MonthRow {
  month: string;              // "2026-10"
  days: number;
  followers: number | null;
  reach: number;
}

export interface Competition {
  listed: boolean;
  accounts: { username: string; followers: number | null; ours: boolean }[];
  topics: { topic: string; ours: number; theirs: number }[];
  missing: string[];
  gaps: { username: string; topic: string; likes: number | null; caption: string; link: string | null; date: string | null }[];
  failed: { username: string; error: string }[];
}

export interface AnalyticsPage {
  sync: MkSync | null;
  brands: string[];
  brand: string | null;
  today: string;
  tiles?: Tiles;
  followers_days?: Point[];
  reach_days?: Point[];
  posts?: BarItem[];
  reels?: BarItem[];
  months?: MonthRow[];
  competition?: Competition;
  audience?: Audience | null;
  ads?: AdsBlock | null;
  /** What the brand still lacks on Marketing → Connections → Brands, per part (field names); null: one account. */
  missing?: { instagram: string[]; ads: string[] } | null;
  /** Its Instagram is given but not read yet (just added): it shows within a minute. */
  reading?: boolean;
}

export interface DirectMessage {
  from: "customer" | "company";
  at: string;
  text: string;
}

export interface ThreadRow {
  brand: string;
  ref: string;
  customer: string;
  last_at: string;
  waiting: boolean;
  window_open: boolean;
  messages: DirectMessage[];
}

export interface MessagesPage {
  period: { key: MkPeriodKey; from: string; to: string };
  sync: MkSync | null;
  brands: string[];
  brand: string | null;
  waiting_only: boolean;
  totals: { threads: number; waiting: number; window_open: number };
  threads: ThreadRow[];
}

/** Marketing → Connections → Brands (GET /api/marketing/brands; agentco/apps/pages/services/brands.py). A token's
 *  value never comes: only its .env name, whether it is saved and whose it is. */
export interface BrandToken {
  var: string;
  set: boolean;
  kind: "main" | "own" | "shared";
}

export interface Brand {
  key: string;
  name: string;
  instagram: string;
  ig_user_id: string;
  page_id: string;
  ad_account_id: string;
  business_id: string;
  competitors: string[];
  seller_ai: boolean;                      // false: the AI seller does not answer this brand's customers
  amo_sources: string[];                   // the amoCRM sources its chats come through
  ig_token: BrandToken;
  ads_token: BrandToken;
}

export interface BrandsPage {
  brands: Brand[];
  readable: boolean;                       // false: META_BRANDS is not JSON: shown as such, never written over
  tokens: { var: string; set: boolean; main: boolean; brands: string[] }[];   // tokens brands use (main left out)
  main: { var: string; set: boolean };
  single: { ig_user_id: string; page_id: string; ad_account_id: string };     // the company's one account
}

/** POST /api/marketing/brands/save | remove */
export interface BrandAnswer {
  ok: boolean;
  key: string;
  name: string;
  restarted: boolean;
}

/** POST /api/marketing/brands/check (a saved brand) and /api/marketing/brands/try (a brand as typed): what Meta said. */
export interface BrandCheckAnswer {
  brand: string;
  accounts?: import("./Readiness").ReadyAnswer;
  ads?: import("./Readiness").ReadyAnswer;
  posts?: import("./Readiness").ReadyAnswer;
  direct?: import("./Readiness").ReadyAnswer;
}
