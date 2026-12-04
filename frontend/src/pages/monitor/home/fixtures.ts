/* A fictional company's business page (Demo Burger). */
import type { BlockDetail, BusinessPage, Card } from "./types";

const none = { state: "none", good: null, pct: null, against: "none" } as const;

export const SALES: Card = { id: "pos.sales_today", name: "Sales today", unit: "money", main: 18450000, currency: "UZS",
  others: { USD: 1240 }, compare: { state: "up", good: true, pct: 12.5, against: "same_time_last_week" },
  stale_since: null, at: "2026-10-17T14:05:00+05:00" };
export const CASH: Card = { id: "bank.cash", name: "Cash in the bank", unit: "money", main: 186400000, currency: "UZS",
  others: {}, compare: { state: "none", good: null, pct: null, against: "yesterday_close" },
  stale_since: "2026-10-17T11:00:00+05:00", at: "2026-10-17T11:00:00+05:00" };
export const AT_WORK: Card = { id: "attendance.at_work", name: "At work now", unit: "count", main: 7, currency: null,
  others: {}, compare: none, stale_since: null, at: "2026-10-17T14:05:00+05:00" };
export const LATE: Card = { id: "attendance.late", name: "Late today", unit: "count", main: 2, currency: null,
  others: {}, compare: none, stale_since: null, at: "2026-10-17T14:05:00+05:00" };
export const ADS: Card = { id: "ads.spend_today", name: "Ad spend today", unit: "money", main: 12.5, currency: "USD",
  others: {}, compare: none, stale_since: null, at: "2026-10-17T14:00:00+05:00" };

export const WON: Card = { id: "crm.won_today", name: "Deals won today", unit: "money", main: 5000000, currency: "UZS",
  others: {}, compare: none, stale_since: null, at: "2026-10-17T14:00:00+05:00" };

export const PAGE: BusinessPage = { empty: false, top: [SALES, CASH, AT_WORK], attention: [LATE], second: [ADS],
  available: [SALES, CASH, AT_WORK, LATE, ADS, WON].map((c) => ({ id: c.id, name: c.name })), hidden: [], added: [],
  waiting: [], as_of: "2026-10-17T14:05:00+05:00" };
export const EMPTY: BusinessPage = { empty: true, top: [], attention: [], second: [], available: [], hidden: [], added: [],
  waiting: [], as_of: PAGE.as_of };

export const DETAIL: BlockDetail = { card: SALES, source: "BILLZ", at: SALES.at,
  breakdown: [{ label: "Chilonzor", value: { UZS: 11000000 } }, { label: "Yunusobod", value: { UZS: 7450000 } }],
  today: [{ at: "2026-10-17T10:00:00+05:00", value: 2000000 }, { at: "2026-10-17T14:05:00+05:00", value: 18450000 }],
  days: [{ date: "2026-10-15", value: 30100000 }, { date: "2026-10-16", value: 29000000 }] };
