import type { Employee } from "@/data/people";

export type KpiKey = "total" | "applicants" | "new" | "resigned";
export type Trend = "up" | "down";

export interface KpiStat {
  /** Also the label key: `home.kpi.<id>` via `tEnum`. */
  id: KpiKey;
  value: number;
  /** Signed percentage change (25.5 → "+25,5%"); rendered with `formatPercent`. */
  deltaPercent: number;
  trend: Trend;
  /** "good" = green badge, "bad" = red badge. */
  sentiment: "good" | "bad";
  /** Module route the tile links to. */
  href: string;
}

export type PerformanceRange = "3m" | "7m" | "12m";

export interface PerformancePoint {
  id: string;
  /** ISO first day of the month; the axis label comes from `formatMonthShort`. */
  monthStart: string;
  project: number;
  product: number;
}

export type HeadcountPeriod = "all" | "year" | "month";
export type HeadcountSegmentKey = "others" | "onboarding" | "offboarding";

export interface HeadcountSegment {
  id: string;
  period: HeadcountPeriod;
  /** Label key: `home.headcount.segment.<segment>` via `tEnum`. */
  segment: HeadcountSegmentKey;
  value: number;
  color: string;
  href: string;
}

export interface HeadcountSummary {
  period: HeadcountPeriod;
  total: number;
  segments: HeadcountSegment[];
}

export interface HomeEmployeeFilters {
  query: string;
  office: string;
  jobTitle: string;
  status: string;
}

/** What the Home table shows of a person: work data only (the server sends nothing personal to Home). */
export interface HomeEmployee
  extends Pick<Employee, "id" | "employeeNo" | "name" | "email" | "jobTitle" | "department" | "office" | "status" | "employmentType" | "managerId" | "joinDate" | "avatarTint"> {
  /** "@Gulnoratursunova" style handle of the line manager (reference column "Line Manager"). */
  managerHandle: string;
}
