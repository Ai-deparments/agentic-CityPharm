import type { ReportKey } from "../../data/types";
import type { ReportDefinition } from "./define-report";
import { employeeDataReport } from "./employee-data";
import { headcountReport, offboardingReport, onboardingReport, turnoverReport } from "./people-flow";
import { recruitmentPipelineReport } from "./recruitment";
import { timeOffBalanceReport, timeOffScheduleReport } from "./time-off";

export const REPORT_DEFINITIONS: Record<ReportKey, ReportDefinition> = {
  headcount: headcountReport,
  onboarding: onboardingReport,
  offboarding: offboardingReport,
  "time-off-balance": timeOffBalanceReport,
  "recruitment-pipeline": recruitmentPipelineReport,
  "employee-data": employeeDataReport,
  "time-off-schedule": timeOffScheduleReport,
  turnover: turnoverReport,
};

export { employeeDataFilters } from "./employee-data";
export type { ReportDefinition, ReportPayload, ReportTab } from "./define-report";
