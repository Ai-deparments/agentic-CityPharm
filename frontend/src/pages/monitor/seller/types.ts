/* What the Seller pages' API answers (agentco/apps/pages/services/seller.py). Times are milliseconds. */
/** The channels customers chat in (each with its AI switch and its day's numbers): the seller's bot, Instagram,
 *  amoCRM's chats and the company's own Telegram account ("tga", services/telegram-account). */
export type ChatChannel = "tg" | "ig" | "amo" | "tga";
/** Where a customer came from: a chat, or "form" (a Meta lead form's entry: a lead only, never a chat). */
export type Channel = ChatChannel | "form";
export type State = "ok" | "warn" | "bad" | "off";

export interface AiSwitch { off: boolean; by: string | null; at: number | null }
export type AiState = Record<ChatChannel, AiSwitch>;

export interface Check { state: State; code: string; detail?: string; bot?: string; keys?: string[]; fields?: string[]; brand?: string; pending?: number; account?: string; only?: boolean }
export interface Health {
  telegram: Check;
  telegram_account?: Check;
  instagram: Check & { webhook?: Check; subscriptions?: Check[]; missing?: string[] };
  amocrm?: Check;
}

/** Test mode (Marketing → Messages → Channels and testing): from the page, or the server's .env when never switched there. */
/** The Telegram account the main bot tells of new leads (GET /api/seller/lead-notify); none set: the owner. */
export interface LeadNotify { set: boolean; chat: string; label: string; by: string | null; at: number | null; bot: string }
export interface Tester { id: number; scope: "telegram" | "instagram"; who: string; by: string; at: number }
export interface Testing {
  on: boolean; from: "page" | "env"; by: string | null; at: number | null; testers: Tester[]; env_testers: number;
  wait?: { seconds: number; from: "page" | "env" };   // the wait before answering (2026-11-21)
}

export interface Overview {
  now: number;
  tz: string;
  company: string;
  live: boolean;
  testing?: Testing;
  pause_minutes: number;
  health: Health;
  ai: AiState;
  orders_open: Partial<Record<OrderKind, number>>;
  waiting: Partial<Record<ChatChannel, number>>;
  /** The kinds the desk ever kept: Orders shows only to a company that has had an order. */
  kinds?: OrderKind[];
}

export interface ConvItem {
  id: number;
  channel: ChatChannel;
  brand: string;
  name: string;
  handle: string;
  source: string;
  last_text: string;
  last_author: Author;
  last_dir: "in" | "out";
  last_error: string | null;
  last_kind: Kind;
  last_at: number;
  waiting_since: number | null;
  paused: boolean;
  paused_until: number | null;
  taken_by: string | null;
  orders: number;
  leads: number;
  handoffs: number;
  stage: Stage | null;
  heat: Heat | null;
}
/** An account customers write to: the seller's Telegram bot ("tg"), one Instagram account ("ig:<brand>") or amoCRM's chats ("amo"). */
export interface Account { key: string; channel: ChatChannel; brand: string; username: string }

export interface ConvList { items: ConvItem[]; ai: AiState; now: number; accounts?: Account[] }

export type Author = "customer" | "bot" | "staff" | "staff_app";
export type Kind = "dm" | "command" | "comment" | "comment_reply";
export type Stage = "new" | "need" | "offer" | "decision" | "ordered" | "lost";
export type Heat = "cold" | "warm" | "hot";
export type OrderKind = "order" | "lead" | "handoff";
export type OrderStatus = "new" | "in_progress" | "done" | "cancelled";

export interface Line {
  id: number;
  dir: "in" | "out";
  author: Author;
  kind: Kind;
  text: string;
  staff: string | null;
  error: string | null;
  at: number;
  media: { kind: string; name: string }[];
}
export interface Event {
  type: OrderKind | "demand" | "search" | "amo";        // amo: given to an operator in amoCRM (2026-11-17)
  id?: number;
  at: number;
  summary: string;
  status?: string;
  phone?: string;
  name?: string;
  found?: number | null;
  operator?: string;
}
export interface Item { name: string; quantity: number; unit?: string; price?: number | null }
export interface CardOrder {
  id: number; kind: OrderKind; summary: string; status: OrderStatus; name: string; phone: string; delivery: string;
  address: string; items: Item[]; at: number;
}
export interface Customer {
  id: number;
  channel: ChatChannel;
  brand: string;
  ref: string;
  name: string;
  username: string;
  handle: string;
  source: string;
  created_at: number | null;
  phone: string;
  paused: boolean;
  paused_until: number | null;
  taken_by: string | null;
  missed: number;
  last_in: number | null;
  window_open: boolean;
  stage: Stage | null;
  heat: Heat | null;
  stage_by: string | null;
  stage_at: number | null;
  orders: CardOrder[];
  demand: { query: string; status: string; at: number }[];
}
export interface Conversation { customer: Customer; messages: Line[]; events: Event[]; total: number; more: boolean; now: number }

export interface OrderRow extends CardOrder {
  customer_id: number;
  channel: Channel;
  brand?: string;
  customer: string;
  source: string;
  /** Where it came from, to open: a form lead's ad as people saw it (its Instagram post, else Meta's preview). */
  link?: string;
  /** A chat's lead: the customer's @username, what they asked, the sum worked out with them (so'm), the chat in the
   *  manager's own app (t.me/…, ig.me/…) and its row in the company's Google Sheet. */
  username?: string;
  asked?: string;
  amount?: number | null;
  chat_url?: string;
  sheet_url?: string;
  handled_by: string | null;
  handled_at: number | null;
}
export interface OrdersPage {
  kind: OrderKind; status: string; counts: Partial<Record<OrderKind, number>>; items: OrderRow[];
  /** How many of this kind are in each status: the tabs' numbers. */
  by_status?: Partial<Record<OrderStatus, number>>;
  /** The brand picked ("" every brand, "-" none known) and each brand with how many in these statuses. */
  brand?: string;
  brands?: { brand: string; n: number }[];
}

export interface DayStats { incoming: number; sent: number; failed: number; held: number; waiting: number }
export interface StatusPage {
  health: Health;
  setup: {
    front: string; front_ok: boolean; front_key: boolean; agent: string; agent_ok: boolean; package: boolean;
    bot_token: boolean; app_secret: boolean; verify_token: boolean; instagram: { brand: string; username: string }[];
    webhook_url: string;
    amocrm?: { on: boolean; missing: string[]; webhook_url: string };
  };
  ai: AiState;
  today: Record<ChatChannel, DayStats>;
  activity: Partial<Record<ChatChannel, { customers_day: number; customers_week: number; messages_day: number; last_in: number | null }>>;
  settings: { live: boolean; testers: number; pause_minutes: number; reply_delay: number };
}

export interface SendDone { ok: boolean; code?: string; detail?: string; paused_until?: number }
