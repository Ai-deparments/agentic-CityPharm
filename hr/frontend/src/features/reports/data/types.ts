import type { AvatarTint, EmployeeStatus, EmploymentType } from "@/data/people";

export type ReportKey =
  | "headcount"
  | "onboarding"
  | "offboarding"
  | "time-off-balance"
  | "recruitment-pipeline"
  | "employee-data"
  | "time-off-schedule"
  | "turnover";

export const REPORT_KEYS: readonly ReportKey[] = [
  "headcount",
  "onboarding",
  "offboarding",
  "time-off-balance",
  "recruitment-pipeline",
  "employee-data",
  "time-off-schedule",
  "turnover",
];

export const isReportKey = (value: string | undefined): value is ReportKey => REPORT_KEYS.includes(value as ReportKey);

/** Sub-reports of "Employee Data Reports" (frames 98–100; "Employee Tenure" is named but never shown). */
export type EmployeeDataTab = "age" | "gender" | "birthday" | "tenure";
export const EMPLOYEE_DATA_TABS: readonly EmployeeDataTab[] = ["age", "gender", "birthday", "tenure"];
export const isEmployeeDataTab = (value: string | null): value is EmployeeDataTab => EMPLOYEE_DATA_TABS.includes(value as EmployeeDataTab);

export interface DateRange {
  from: string;
  to: string;
}

/** Which controls a report shows in its filter bar (order = display order). */
export type FilterKind = "range" | "status" | "type" | "department" | "job" | "office" | "gender" | "reason";

/** `""` means "All …" for every select. */
export interface ReportFilters {
  range: DateRange | null;
  status: string;
  type: string;
  department: string;
  job: string;
  office: string;
  gender: string;
  reason: string;
}

export const EMPTY_FILTERS: ReportFilters = { range: null, status: "", type: "", department: "", job: "", office: "", gender: "", reason: "" };

/** Fields shared by every per-employee report row (the "Employee Name" cell and the common filters). */
export interface PersonRow {
  id: string;
  employeeId: string;
  employeeNo: string;
  name: string;
  email: string;
  avatarTint: AvatarTint;
  department: string;
  jobTitle: string;
  office: string;
  status: EmployeeStatus;
  employmentType: EmploymentType;
  gender: "Female" | "Male";
}

export interface EmployeeProfileRow extends PersonRow {
  age: number;
  birthDate: string;
  joinDate: string;
  tenureMonths: number;
  tenureLabel: string;
}

export type OffboardingReason = "Resignation" | "Contract Ended" | "Termination" | "Retirement";
export const OFFBOARDING_REASONS: readonly OffboardingReason[] = ["Resignation", "Contract Ended", "Termination", "Retirement"];

export interface ResignationRow extends PersonRow {
  joinDate: string;
  resignationDate: string;
  lastWorkingDate: string;
  lengthOfService: string;
  reason: OffboardingReason;
}

export interface TimeOffBalanceRow extends PersonRow {
  entitlement: number;
  carryOver: number;
  request: number;
  balance: number;
}

export type TimeOffType = "Annual" | "Engagement" | "Unpaid Time Off" | "Sick Leave (Unpaid)" | "Sick Leave (Paid)" | "Relative Funeral";
export const TIME_OFF_TYPES: readonly TimeOffType[] = ["Annual", "Engagement", "Unpaid Time Off", "Sick Leave (Unpaid)", "Sick Leave (Paid)", "Relative Funeral"];

export interface TimeOffScheduleRow extends PersonRow {
  from: string;
  to: string;
  type: TimeOffType;
}

export interface PipelineRow {
  id: string;
  jobTitle: string;
  department: string;
  office: string;
  openedAt: string;
  applied: number;
  screening: number;
  interview: number;
  offer: number;
  hired: number;
}

export interface DonutChartSpec {
  kind: "donut";
  data: readonly { name: string; value: number; color: string }[];
  /** Show the share next to each legend label (frames 98, 99) or labels only (frame 102). */
  showShare: boolean;
}

export interface BarChartSpec {
  kind: "bar";
  data: readonly { label: string; value: number | null }[];
  unit: "percent" | "count";
}

export type ChartSpec = DonutChartSpec | BarChartSpec;

export interface SummaryItem {
  label: string;
  value: string;
}
