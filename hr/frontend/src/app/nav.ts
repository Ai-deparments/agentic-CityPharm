// Single source of truth for shell navigation (ux-0412): one flat list of sections in the sidebar, each section's pages
// as tabs at the top of the page (SectionBar), its one-line hint, and where the section is set up. A new page is one
// line in its section's `tabs`. The static page index of the global search is built from the same list.
import type { ComponentType } from "react";
import { t } from "@/i18n";
import {
  BriefcaseBusiness,
  CircleHelp,
  FileText,
  House,
  ListChecks,
  Newspaper,
  PieChart,
  Settings,
  Sparkles,
  Users,
} from "lucide-react";
import { AttendanceIcon, PayrollIcon, TimeOffIcon } from "./layout/icons";

export type NavIcon = ComponentType<{ size?: number | string; strokeWidth?: number | string; className?: string }>;

export interface NavLeaf {
  label: string;
  to: string;
  /** A platform page outside the HR pages (e.g. the Staff page at /monitor#staff): a plain link, not a router path. */
  external?: boolean;
  /** Other paths that belong to this tab (a candidate's card belongs to «Nomzodlar»). */
  match?: readonly string[];
}

/** One row of the sidebar = one section of the app. */
export interface NavSection {
  id: string;
  label: string;
  icon: NavIcon;
  /** One plain sentence under the section's title: what is done here. */
  hint?: string;
  /** Paths this section owns (every tab's path is owned too). */
  base: readonly string[];
  /** The section's pages, shown as tabs; the sidebar row opens the first one the account may open. */
  tabs: readonly NavLeaf[];
  /** «Bu boʻlim sozlamalari»: where this section is set up (a page, or a card of the Settings map: /settings#card). */
  settings?: string;
  /** A live count read from the server (`app/nav-badges.ts`); shown only when above zero. */
  badgeKey?: "openTickets";
}

export const HOME_PATH = "/";

const one = (label: string, to: string): NavLeaf[] => [{ label, to }];

export const MAIN_NAV: readonly NavSection[] = [
  { id: "home", label: t("shell.nav.dashboard"), icon: House, base: [], tabs: one(t("shell.nav.dashboard"), HOME_PATH) },
  {
    id: "employees",
    label: t("shell.nav.employees"),
    icon: Users,
    hint: t("shell.hint.employees"),
    base: ["/employees"],
    settings: "/settings#kompaniya",
    tabs: [
      { label: t("shell.nav.employees.manage"), to: "/employees" },
      { label: t("shell.nav.employees.directory"), to: "/employees/directory" },
      { label: t("shell.nav.employees.orgChart"), to: "/employees/org-chart" },
      { label: t("shell.nav.employees.reyting"), to: "/employees/reyting" },
    ],
  },
  {
    id: "attendance",
    label: t("shell.nav.attendance"),
    icon: AttendanceIcon,
    hint: t("shell.hint.attendance"),
    base: ["/attendance"],
    settings: "/attendance/settings",
    tabs: [
      { label: t("shell.nav.attendance.smena"), to: "/attendance/smena" },
      { label: t("shell.nav.attendance.team"), to: "/attendance/team" },
      { label: t("shell.nav.attendance.employee"), to: "/attendance/employee" },
    ],
  },
  {
    id: "time-off",
    label: t("shell.nav.timeOff"),
    icon: TimeOffIcon,
    hint: t("shell.hint.timeOff"),
    base: ["/time-off"],
    settings: "/time-off/settings",
    tabs: [
      { label: t("shell.nav.timeOff.requests"), to: "/time-off/requests" },
      { label: t("shell.nav.timeOff.calendar"), to: "/time-off/calendar" },
    ],
  },
  {
    id: "payroll",
    label: t("shell.nav.payroll"),
    icon: PayrollIcon,
    hint: t("shell.hint.payroll"),
    base: ["/payroll", "/payslip"],
    settings: "/settings#ish-haqi",
    tabs: [
      { label: t("shell.nav.payroll.employee"), to: "/payroll/employee" },
      { label: t("shell.nav.payroll.adjustments"), to: "/payroll/adjustments" },
      { label: t("shell.nav.payroll.periods"), to: "/payroll/periods" },
      { label: t("shell.nav.payroll.payslip"), to: "/payslip" },
    ],
  },
  {
    id: "recruitment",
    label: t("shell.nav.recruitment"),
    icon: BriefcaseBusiness,
    hint: t("shell.hint.recruitment"),
    base: ["/recruitment"],
    settings: "/settings#ishga-qabul",
    tabs: [
      { label: t("shell.nav.recruitment.jobs"), to: "/recruitment/jobs" },
      { label: t("shell.nav.recruitment.candidates"), to: "/recruitment/candidates", match: ["/recruitment/card"] },
      { label: t("shell.nav.recruitment.inbound"), to: "/recruitment/inbound" },
      { label: t("shell.nav.recruitment.reserve"), to: "/recruitment/reserve" },
      { label: t("shell.nav.recruitment.zaxira"), to: "/recruitment/zaxira" },
      { label: t("shell.nav.recruitment.outreach"), to: "/recruitment/outreach" },
      { label: t("shell.nav.recruitment.lessons"), to: "/recruitment/lessons" },
      { label: t("shell.nav.recruitment.jonli"), to: "/recruitment/jonli" },
    ],
  },
  {
    id: "checklist",
    label: t("shell.nav.checklist"),
    icon: ListChecks,
    hint: t("shell.hint.checklist"),
    base: ["/checklist"],
    settings: "/checklist/settings",
    tabs: [
      { label: t("shell.nav.checklist.todos"), to: "/checklist/todos" },
      { label: t("shell.nav.checklist.all"), to: "/checklist/tasks", match: ["/checklist/people"] },
      { label: t("shell.nav.checklist.onboarding"), to: "/checklist/onboarding" },
      { label: t("shell.nav.checklist.probation"), to: "/checklist/probation" },
      { label: t("shell.nav.checklist.offboarding"), to: "/checklist/offboarding" },
    ],
  },
  { id: "documents", label: t("shell.topLinks.documents"), icon: FileText, hint: t("shell.hint.documents"), base: ["/documents"], tabs: one(t("shell.topLinks.documents"), "/documents") },
  { id: "news", label: t("shell.topLinks.news"), icon: Newspaper, hint: t("shell.hint.news"), base: ["/news"], tabs: one(t("shell.topLinks.news"), "/news") },
  { id: "reports", label: t("shell.topLinks.reports"), icon: PieChart, hint: t("shell.hint.reports"), base: ["/reports"], tabs: one(t("shell.topLinks.reports"), "/reports") },
  {
    id: "materials",
    label: t("shell.nav.materials"),
    icon: Sparkles,
    hint: t("shell.hint.materials"),
    base: ["/materiallar"],
    settings: "/settings#bot",
    tabs: [
      { label: t("shell.nav.materials.files"), to: "/materiallar" },
      { label: t("shell.nav.materials.lessons"), to: "/materiallar/darslar" },
    ],
  },
];

export const BOTTOM_NAV: readonly NavSection[] = [
  { id: "help", label: t("shell.nav.help"), icon: CircleHelp, hint: t("shell.hint.help"), base: ["/help"], tabs: one(t("shell.nav.help"), "/help"), badgeKey: "openTickets" },
  { id: "settings", label: t("shell.nav.settings"), icon: Settings, hint: t("shell.hint.settings"), base: ["/settings"], tabs: one(t("shell.nav.settings"), "/settings") },
];

/**
 * The permission a page needs, most specific first — the same keys the server's views require (hrapp/apps/hr).
 * Hiding a page is convenience only: every request is decided on the server, which answers 403 whatever the menu shows.
 * Pages not listed are open to everyone who may open the HR pages; the server narrows what they show to the caller's
 * scope (own records, own team).
 */
const PAGE_PERMISSIONS: readonly (readonly [string, string | readonly string[]])[] = [
  ["/checklist/tasks", "hr.checklists.view"],
  ["/checklist/people", "hr.checklists.view"],
  ["/checklist/onboarding", "hr.checklists.view"],
  ["/checklist/probation", "hr.checklists.view"],
  ["/checklist/offboarding", "hr.checklists.view"],
  ["/checklist/settings", "hr.checklists.view"],
  ["/time-off/settings", "hr.time_off_admin.view"],
  ["/attendance/settings", "hr.attendance_admin.view"],
  ["/attendance/smena", "hr.attendance.view"],
  // the employees' rating: any one of its axes' permissions (the server shows only the axes the account may see)
  ["/employees/reyting", ["hr.attendance.view", "hr.checklists.view", "hr.time_off.view", "hr.payroll.view"]],
  ["/payroll/settings", "hr.payroll_admin.view"],
  // the month's sheet and its archive: HR, or finance (read-only, approves edit requests; owner 20.11)
  ["/payroll/employee", ["hr.payroll.view", "hr.payroll_finance.view"]],
  ["/payroll/periods", ["hr.payroll.view", "hr.payroll_finance.view"]],
  ["/payroll", "hr.payroll.view"],
  ["/recruitment", "hr.recruitment.view"],
  ["/reports", "hr.reports.view"],
  ["/settings/company", "hr.settings.view"],
  ["/settings/hh", "hr.settings.view"],               // hh.uz: the keys and the employer's OAuth connection (hrapp/hh/web.py)
  ["/settings/offices", "hr.settings.view"],
  ["/settings/departments", "hr.settings.view"],
  ["/settings/job-titles", "hr.settings.view"],
  ["/settings/work-schedules", "hr.settings.view"],
  ["/settings/permissions", "hr.settings.view"],
  ["/settings/integrations", "hr.settings.view"],
  ["/settings/subscription", "hr.settings.view"],
  ["/materiallar/darslar", "hr.checklists.view"],
  ["/materiallar", "hr.settings.view"],
];

/** The permission `pathname` needs, or null when the page is open to every HR account. */
export function permissionFor(pathname: string): string | readonly string[] | null {
  const path = pathname.split("#")[0] ?? pathname;
  const hit = PAGE_PERMISSIONS.find(([prefix]) => path === prefix || path.startsWith(`${prefix}/`));
  return hit ? hit[1] : null;
}

/** Whether an account whose permissions `can` answers for may open `pathname`. */
export function mayOpen(pathname: string, can: (permission: string) => boolean): boolean {
  const permission = permissionFor(pathname);
  if (permission === null) return true;
  return typeof permission === "string" ? can(permission) : permission.some((p) => can(p));
}

/** True when `pathname` is `to` or lies beneath it ("/employees/emp-001" is under "/employees"). */
export function isPathUnder(pathname: string, to: string): boolean {
  if (to === "/") return pathname === "/";
  return pathname === to || pathname.startsWith(`${to}/`);
}

const ALL_SECTIONS: readonly NavSection[] = [...MAIN_NAV, ...BOTTOM_NAV];

/** The section the page at `pathname` belongs to (null for pages outside the menu: messages, notifications…). */
export function sectionFor(pathname: string, sections: readonly NavSection[] = ALL_SECTIONS): NavSection | null {
  if (pathname === HOME_PATH) return sections.find((s) => s.id === "home") ?? null;
  return (
    sections.find((s) =>
      s.base.some((b) => isPathUnder(pathname, b)) || s.tabs.some((tab) => tab.to !== HOME_PATH && isPathUnder(pathname, tab.to)),
    ) ?? null
  );
}

/** Sections whose pages draw their own head (Home's greeting, the Settings map and its «back» head): no SectionBar. */
export const OWN_HEAD_SECTIONS: ReadonlySet<string> = new Set(["home", "settings"]);

/** The tab whose path (or one of its `match` paths) is the longest prefix of the current path, so detail pages keep
 *  their tab lit; null on a page of the section that is no tab (its settings page). */
export function activeTab(section: NavSection, pathname: string): NavLeaf | null {
  let best: NavLeaf | null = null;
  let length = -1;
  for (const tab of section.tabs) {
    for (const to of [tab.to, ...(tab.match ?? [])]) {
      if (isPathUnder(pathname, to) && to.length > length) {
        best = tab;
        length = to.length;
      }
    }
  }
  return best;
}

/** Where the sidebar row of a section leads: its first tab. */
export const sectionHome = (section: NavSection): string => section.tabs[0]?.to ?? HOME_PATH;

export interface SearchPage {
  label: string;
  /** Where the page lives, shown as the secondary line of a search result. */
  section: string;
  to: string;
}

const INBOX = t("shell.search.section.inbox");
const SETTINGS = t("shell.nav.settings");
const HELP = t("shell.nav.help");

const EXTRA_PAGES: readonly SearchPage[] = [
  { label: t("shell.search.page.notifications"), section: INBOX, to: "/notifications" },
  { label: t("shell.search.page.notificationSettings"), section: INBOX, to: "/notifications/settings" },
  { label: t("shell.search.page.messages"), section: INBOX, to: "/messages" },
  { label: t("shell.search.page.companyInfo"), section: SETTINGS, to: "/settings/company" },
  { label: t("shell.search.page.offices"), section: SETTINGS, to: "/settings/offices" },
  { label: t("shell.search.page.departments"), section: SETTINGS, to: "/settings/departments" },
  { label: t("shell.search.page.jobTitles"), section: SETTINGS, to: "/settings/job-titles" },
  { label: t("shell.search.page.workSchedules"), section: SETTINGS, to: "/settings/work-schedules" },
  { label: t("shell.search.page.permissions"), section: SETTINGS, to: "/settings/permissions" },
  { label: t("shell.search.page.integrations"), section: SETTINGS, to: "/settings/integrations" },
  { label: t("shell.search.page.subscription"), section: SETTINGS, to: "/settings/subscription" },
  { label: t("shell.search.page.password"), section: SETTINGS, to: "/settings/password" },
  { label: t("shell.search.page.attendanceSettings"), section: SETTINGS, to: "/attendance/settings" },
  { label: t("shell.search.page.timeOffSettings"), section: SETTINGS, to: "/time-off/settings" },
  { label: t("shell.search.page.payrollSettings"), section: SETTINGS, to: "/payroll/settings" },
  { label: t("shell.search.page.payrollRules"), section: SETTINGS, to: "/payroll/rules" },
  { label: t("shell.search.page.recruitmentSettings"), section: SETTINGS, to: "/recruitment/settings" },
  { label: t("shell.search.page.checklistSettings"), section: SETTINGS, to: "/checklist/settings" },
  { label: t("shell.search.page.faq"), section: HELP, to: "/help/faq" },
  { label: t("shell.search.page.privacyPolicy"), section: HELP, to: "/help/privacy-policy" },
  { label: t("shell.search.page.keyboardShortcuts"), section: HELP, to: "/help/keyboard-shortcuts" },
  { label: t("shell.search.page.contactSupport"), section: HELP, to: "/help/contact-support" },
];

export const SEARCH_PAGES: readonly SearchPage[] = [
  ...ALL_SECTIONS.flatMap((section): SearchPage[] =>
    section.tabs
      .filter((tab) => !tab.external)
      .map((tab) => ({ label: tab.label, section: section.tabs.length > 1 ? section.label : t("shell.search.section.module"), to: tab.to })),
  ),
  ...EXTRA_PAGES,
];
