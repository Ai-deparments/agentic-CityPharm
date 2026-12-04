/* Where the monitor is: everything after # — "#<view>?<filters>&range=…&item=…" — exactly as the old page wrote it,
   so links and bookmarks keep working (`#live?status=flagged&person=12&name=Aziz&range=7d&item=4031`). */
import type { IconName } from "../../components/Icon";
import type { MonitorTexts } from "./texts";
import type { Permission } from "./types";

export const VIEWS = ["home", "live", "people", "botusers", "roles", "groups", "staff", "insights", "costs", "departments", "accounts",
  "connections", "sheets", "knowledge", "marketing-analytics", "marketing-messages", "marketing-connections",
  "bosh", "taminot", "taminot-order", "taminot-abc", "taminot-dead", "taminot-suppliers", "hr", "kamera", "kamera-events"] as const;
export type View = (typeof VIEWS)[number];

/** Who may open a view (nobody else gets it: the address falls back to home). */
export const GATES: Record<View, Permission | null> = {
  home: "business.view",
  live: "monitor.view", people: "monitor.view", insights: "monitor.view", costs: "monitor.view",
  botusers: "people.manage", roles: "people.manage", groups: "people.manage", staff: "staff.view",
  departments: "settings.view", connections: "settings.view", sheets: "settings.view",
  accounts: "users.manage",
  knowledge: "company.edit",
  "marketing-analytics": "marketing.view", "marketing-messages": "seller.view", "marketing-connections": "marketing.view",
  bosh: "business.view", taminot: "business.view", "taminot-order": "business.view", "taminot-abc": "business.view", "taminot-dead": "business.view",
  "taminot-suppliers": "business.view", kamera: "business.view", "kamera-events": "business.view",
  hr: "staff.view",
};

/** The procurement (Taʼminot) pages, in the menu's order (taminot/TaminotViews.tsx, services/taminot.py). */
export const TAMINOT_VIEWS: readonly View[] = ["taminot", "taminot-order", "taminot-abc", "taminot-dead", "taminot-suppliers"];
/** The camera pages (kamera/KameraViews.tsx, services/kamera.py). */
export const KAMERA_VIEWS: readonly View[] = ["kamera", "kamera-events"];

/** The Marketing pages (docs/marketing.md → Marketing pages), under the Marketing department in the menu (panels.ts):
 *  each brand's Instagram analytics, the messages (the seller desk, docs/seller-desk.md), then its connections: the
 *  brands and what each lacks to launch ads and to post. */
export const MARKETING_VIEWS: readonly View[] = ["marketing-analytics", "marketing-messages", "marketing-connections"];

/** The views that show the whole company: closed to an account limited to some departments, whatever its role (the
 *  server answers them 403 auth.departments; docs/web-access.md → Departments). */
export const COMPANY_WIDE: readonly View[] = ["home", "people", "insights", "costs", "bosh", ...TAMINOT_VIEWS, "hr", ...KAMERA_VIEWS];

/** Whether this person may open a view: its permission, and for an account limited to some departments (`wide`
 *  false) not one of the whole company's. */
export function opens(view: View, can: (p: Permission) => boolean, wide = true): boolean {
  const gate = GATES[view];
  return (!gate || can(gate)) && (wide || !COMPANY_WIDE.includes(view));
}

export const RANGES = ["today", "7d", "30d"] as const;
export type Range = (typeof RANGES)[number];

export interface Filters {
  status: string;                // answering | answered | failed | refused | flagged
  person: string;                // a participant's id
  personName: string;            // their name, for the pill ("name" in the address)
  front: string;
  dept: string;
  agent: string;
  q: string;
  page: string;                  // a page inside a framed service (#hr?page=/employees)
}
export type FilterKey = keyof Filters;

export const NO_FILTERS: Filters = { status: "", person: "", personName: "", front: "", dept: "", agent: "", q: "", page: "" };

export interface Route {
  view: View;
  filters: Filters;
  range: Range;
  item: number | null;
}

export function isRange(value: unknown): value is Range {
  return (RANGES as readonly unknown[]).includes(value);
}

/** Where an address without a view (or with one this person may not open) goes: the owner's business page for those
 *  who may see it (not an account limited to some departments: the business home is whole-company), else the
 *  conversations, else the Marketing analytics, else the seller desk (for those who may see only those pages). */
export function homeView(can: (p: Permission) => boolean, wide = true): View {
  if (wide && can("business.view")) return "bosh";            // City Pharm: its own home page (bosh/BoshView.tsx)
  if (can("monitor.view")) return "live";
  if (can("marketing.view")) return "marketing-analytics";
  return can("seller.view") ? "marketing-messages" : "live";
}

/** The route in an address's hash ("" or "#…"). An unknown view, or one this person may not open, is home; a range
 *  that is not in the address is the one this browser remembers. `departments`: those of an account limited to them
 *  (null: every department) — none of the whole company's views, and its Overview is its first department's page. */
export function parseRoute(hash: string, can: (p: Permission) => boolean, savedRange: Range | null,
                           departments: readonly string[] | null = null): Route {
  const wide = departments === null;
  const raw = (hash || `#${homeView(can, wide)}`).replace(/^#/, "");
  const [name, query = ""] = raw.split("?");
  const view = (VIEWS as readonly string[]).includes(name) && opens(name as View, can, wide) ? (name as View) : homeView(can, wide);
  const p = new URLSearchParams(query);
  const range = p.get("range");
  const agent = p.get("agent") || "";
  const dept = p.get("dept") || (!wide && view === "live" && !agent ? departments[0] ?? "" : "");
  return {
    view,
    filters: {
      status: p.get("status") || "", person: p.get("person") || "", personName: p.get("name") || "",
      front: p.get("front") || "", dept, agent, q: p.get("q") || "", page: p.get("page") || "",
    },
    range: isRange(range) ? range : savedRange || "today",
    item: Number(p.get("item")) || null,
  };
}

/** The hash for a route: only what is set, in the old page's order; "today" is not written. */
export function routeString(route: Route, withItem = true): string {
  const f = route.filters;
  const params = new URLSearchParams();
  const add = (key: string, value: string | number | null | undefined) => {
    if (value !== "" && value !== null && value !== undefined) params.append(key, String(value));
  };
  add("status", f.status);
  add("person", f.person);
  add("name", f.person ? f.personName : "");
  add("front", f.front);
  add("dept", f.dept);
  add("agent", f.agent);
  add("q", f.q);
  add("page", f.page);
  add("range", route.range === "today" ? "" : route.range);
  add("item", withItem ? route.item : null);
  const query = params.toString();
  return `#${route.view}${query ? `?${query}` : ""}`;
}

/** Whether two routes show the same list (the view, its filters and range; not the open question). */
export function sameList(a: Route, b: Route): boolean {
  return a.view === b.view && a.range === b.range && JSON.stringify(a.filters) === JSON.stringify(b.filters);
}

/** The filters with one set (or cleared, with ""): setting a department clears the agent, and the other way round. */
export function withFilter(filters: Filters, key: FilterKey, value: string, label = ""): Filters {
  const next = { ...filters };
  if (key === "person") {
    next.person = value;
    next.personName = value ? label : "";
  } else {
    next[key] = value;
  }
  if (key === "agent" && value) next.dept = "";
  if (key === "dept" && value) next.agent = "";
  return next;
}

/** The views in the nav's "Manage" group, in its order (Live is the Overview and the departments' pages). */
export const MANAGE_VIEWS: readonly View[] = ["home", "people", "botusers", "groups", "roles", "staff", "insights", "costs",
  "departments", "accounts", "connections", "sheets", "knowledge"];

/** A view's name in the nav (and the browser's tab). The Departments settings view is "Structure" there, apart from
 *  the list of departments above it. */
export function viewName(t: MonitorTexts, view: View): string {
  return { home: t.home, live: t.overview, people: t.people, botusers: t.botUsers, roles: t.roles, groups: t.groups, staff: t.staff,
    insights: t.insights,
    costs: t.costs, departments: t.structure, accounts: t.accounts, connections: t.connections, sheets: t.sheets,
    knowledge: t.knowledge, "marketing-analytics": t.marketingAnalytics, "marketing-messages": t.marketingMessages,
    "marketing-connections": t.marketingConnections, bosh: t.bosh, taminot: t.tmHome, "taminot-order": t.tmOrder, "taminot-abc": t.tmAbc,
    "taminot-dead": t.tmDead, "taminot-suppliers": t.tmSuppliers, hr: t.hrHome, kamera: t.kamHome, "kamera-events": t.kamEvents }[view];
}

/** A view's title in the bar. */
export function viewTitle(t: MonitorTexts, view: View): string {
  return { home: t.titleHome, live: t.titleLive, people: t.titlePeople, botusers: t.titleBotUsers, roles: t.titleRoles, groups: t.titleGroups,
    staff: t.titleStaff,
    insights: t.titleInsights, costs: t.titleCosts, departments: t.titleDepartments, accounts: t.titleAccounts,
    connections: t.titleConnections, sheets: t.titleSheets, knowledge: t.titleKnowledge,
    "marketing-analytics": t.titleMarketingAnalytics, "marketing-messages": t.titleMarketingMessages,
    "marketing-connections": t.titleMarketingConnections, bosh: t.titleBosh, taminot: t.titleTmHome, "taminot-order": t.titleTmOrder,
    "taminot-abc": t.titleTmAbc, "taminot-dead": t.titleTmDead, "taminot-suppliers": t.titleTmSuppliers, hr: t.titleHr, kamera: t.titleKamHome, "kamera-events": t.titleKamEvents }[view];
}

/** A view's icon in the menu. */
export const VIEW_ICONS: Record<View, IconName> = {
  home: "grid", live: "live", people: "people", botusers: "adduser", roles: "key", groups: "chat", staff: "user", insights: "insights",
  costs: "coin",
  departments: "org", accounts: "shield", connections: "plug", sheets: "table", knowledge: "doc",
  "marketing-analytics": "insights", "marketing-messages": "chat", "marketing-connections": "plug",
  bosh: "grid", taminot: "alert", "taminot-order": "table", "taminot-abc": "insights", "taminot-dead": "clock", "taminot-suppliers": "route",
  hr: "people", kamera: "camera", "kamera-events": "flag",
};
