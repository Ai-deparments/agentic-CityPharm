// The Settings map (ux-0412): every place where something is set up, grouped as a person thinks of it, wherever its page
// lives (/settings/…, /attendance/settings, /payroll/rules…). The map page and each settings page's «back» head read
// it. A card's `id` is its anchor: a section's «Bu boʻlim sozlamalari» opens /settings#<id>.
import type { ComponentType } from "react";
import { Bot, BriefcaseBusiness, Building2, CalendarDays, Clock, KeyRound, ListChecks, UserCog, Wallet } from "lucide-react";
import { t } from "@/i18n";

export interface SettingsLink {
  label: string;
  /** What is set up there, in a few words. */
  hint: string;
  to: string;
}

export interface SettingsCard {
  id: string;
  title: string;
  /** One line: what this card sets up. */
  hint: string;
  icon: ComponentType<{ size?: number | string; strokeWidth?: number | string; className?: string }>;
  links: readonly SettingsLink[];
}

export const SETTINGS_MAP: readonly SettingsCard[] = [
  {
    id: "kompaniya",
    title: t("settings.map.company"),
    hint: t("settings.map.company.hint"),
    icon: Building2,
    links: [
      { label: t("settings.nav.company"), hint: t("settings.map.link.company"), to: "/settings/company" },
      { label: t("settings.nav.offices"), hint: t("settings.map.link.offices"), to: "/settings/offices" },
      { label: t("settings.nav.departments"), hint: t("settings.map.link.departments"), to: "/settings/departments" },
      { label: t("settings.nav.jobTitles"), hint: t("settings.map.link.jobTitles"), to: "/settings/job-titles" },
      { label: t("settings.nav.subscription"), hint: t("settings.map.link.subscription"), to: "/settings/subscription" },
    ],
  },
  {
    id: "ish-vaqti",
    title: t("settings.map.workTime"),
    hint: t("settings.map.workTime.hint"),
    icon: Clock,
    links: [
      { label: t("settings.nav.workSchedules"), hint: t("settings.map.link.workSchedules"), to: "/settings/work-schedules" },
      { label: t("attendance.settings.title"), hint: t("settings.map.link.attendance"), to: "/attendance/settings" },
    ],
  },
  {
    id: "ish-haqi",
    title: t("settings.map.payroll"),
    hint: t("settings.map.payroll.hint"),
    icon: Wallet,
    links: [
      { label: t("payroll.settings.title"), hint: t("settings.map.link.payroll"), to: "/payroll/settings" },
      { label: t("payrollV2.rules.title"), hint: t("settings.map.link.payrollRules"), to: "/payroll/rules" },
    ],
  },
  {
    id: "tatil",
    title: t("settings.map.timeOff"),
    hint: t("settings.map.timeOff.hint"),
    icon: CalendarDays,
    links: [
      { label: t("time-off.settings.holiday"), hint: t("settings.map.link.holidays"), to: "/time-off/settings/holiday" },
      { label: t("time-off.settings.types"), hint: t("settings.map.link.leaveTypes"), to: "/time-off/settings/types" },
    ],
  },
  {
    id: "ishga-qabul",
    title: t("settings.map.recruitment"),
    hint: t("settings.map.recruitment.hint"),
    icon: BriefcaseBusiness,
    links: [
      { label: t("recruitment.settings.workflow"), hint: t("settings.map.link.stages"), to: "/recruitment/settings/workflow" },
      { label: t("recruitment.settings.templates"), hint: t("settings.map.link.templates"), to: "/recruitment/settings/templates" },
      { label: t("recruitment.settings.tags"), hint: t("settings.map.link.tags"), to: "/recruitment/settings/tags" },
      { label: t("settings.nav.hh"), hint: t("settings.map.link.hh"), to: "/settings/hh" },
    ],
  },
  {
    id: "vazifalar",
    title: t("settings.map.checklists"),
    hint: t("settings.map.checklists.hint"),
    icon: ListChecks,
    links: [{ label: t("settings.map.link.checklistTemplates.label"), hint: t("settings.map.link.checklistTemplates"), to: "/checklist/settings" }],
  },
  {
    id: "bot",
    title: t("settings.map.bot"),
    hint: t("settings.map.bot.hint"),
    icon: Bot,
    links: [
      { label: t("yollash.settings.section"), hint: t("settings.map.link.recruitBot"), to: "/recruitment/settings/bot" },
      { label: t("settings.nav.notifications"), hint: t("settings.map.link.notifications"), to: "/settings/notifications" },
      { label: t("shell.nav.materials"), hint: t("settings.map.link.materials"), to: "/materiallar" },
      { label: t("settings.nav.integrations"), hint: t("settings.map.link.integrations"), to: "/settings/integrations" },
    ],
  },
  {
    id: "foydalanuvchilar",
    title: t("settings.map.users"),
    hint: t("settings.map.users.hint"),
    icon: UserCog,
    links: [{ label: t("settings.nav.permissions"), hint: t("settings.map.link.permissions"), to: "/settings/permissions" }],
  },
  {
    id: "hisob",
    title: t("settings.map.account"),
    hint: t("settings.map.account.hint"),
    icon: KeyRound,
    links: [{ label: t("settings.nav.password"), hint: t("settings.map.link.password"), to: "/settings/password" }],
  },
];

/** The card a settings page belongs to (its «back» head names it and lists its neighbours). */
export function settingsCardFor(pathname: string): SettingsCard | null {
  const under = (path: string, to: string) => path === to || path.startsWith(`${to}/`);
  return SETTINGS_MAP.find((card) => card.links.some((link) => under(pathname, link.to) || under(link.to, pathname))) ?? null;
}
