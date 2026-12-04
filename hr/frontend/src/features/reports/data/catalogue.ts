import type { ComponentType } from "react";
import { Briefcase, Timer, TrendingDown, TrendingUp, User, UserMinus, Users } from "lucide-react";
import { t } from "@/i18n";
import type { ReportKey } from "./types";

export interface ReportCard {
  id: ReportKey;
  title: string;
  description: string;
  icon: ComponentType<{ className?: string; strokeWidth?: number | string }>;
}

/** Report index cards in the order of frame 97 (left-to-right, top-to-bottom). Copy comes from `reports.catalogue.*`. */
export const REPORT_CATALOGUE: readonly ReportCard[] = [
  { id: "headcount", title: t("reports.catalogue.headcount.title"), description: t("reports.catalogue.headcount.description"), icon: Users },
  { id: "onboarding", title: t("reports.catalogue.onboarding.title"), description: t("reports.catalogue.onboarding.description"), icon: User },
  { id: "offboarding", title: t("reports.catalogue.offboarding.title"), description: t("reports.catalogue.offboarding.description"), icon: UserMinus },
  { id: "time-off-balance", title: t("reports.catalogue.time-off-balance.title"), description: t("reports.catalogue.time-off-balance.description"), icon: Timer },
  { id: "recruitment-pipeline", title: t("reports.catalogue.recruitment-pipeline.title"), description: t("reports.catalogue.recruitment-pipeline.description"), icon: Briefcase },
  { id: "employee-data", title: t("reports.catalogue.employee-data.title"), description: t("reports.catalogue.employee-data.description"), icon: TrendingUp },
  { id: "time-off-schedule", title: t("reports.catalogue.time-off-schedule.title"), description: t("reports.catalogue.time-off-schedule.description"), icon: Timer },
  { id: "turnover", title: t("reports.catalogue.turnover.title"), description: t("reports.catalogue.turnover.description"), icon: TrendingDown },
];

export const reportCardByKey = (key: ReportKey) => REPORT_CATALOGUE.find((card) => card.id === key);
