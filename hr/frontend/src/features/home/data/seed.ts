import { CHART_COLORS } from "@/components/shared/charts";
import type { HeadcountSegment, KpiStat, PerformancePoint } from "./types";

/** Frame 15: 2×2 KPI grid. Values and deltas are verbatim; the red tile keeps the reference's down-trend icon. Labels: `home.kpi.<id>`. */
export const KPI_SEED: readonly KpiStat[] = [
  { id: "total", value: 3540, deltaPercent: 25.5, trend: "up", sentiment: "good", href: "/employees" },
  { id: "applicants", value: 1150, deltaPercent: 4.1, trend: "up", sentiment: "good", href: "/recruitment/candidates" },
  { id: "new", value: 500, deltaPercent: 5.1, trend: "up", sentiment: "good", href: "/checklist/onboarding" },
  { id: "resigned", value: 93, deltaPercent: 25.5, trend: "down", sentiment: "bad", href: "/checklist/offboarding" },
];

/** Twelve months ending in July so "So'nggi 7 oy" shows exactly Yan–Iyul as in frame 15. */
/** Frame 15 / 17: Others 71, Onboarding 27, Offboarding 23 (= 121) for "Barcha vaqt"; shorter periods are proportional. Labels: `home.headcount.segment.<segment>`. */
export const HEADCOUNT_SEED: readonly HeadcountSegment[] = [
  { id: "hc-all-others", period: "all", segment: "others", value: 71, color: CHART_COLORS.green, href: "/employees" },
  { id: "hc-all-onboarding", period: "all", segment: "onboarding", value: 27, color: CHART_COLORS.yellow, href: "/checklist/onboarding" },
  { id: "hc-all-offboarding", period: "all", segment: "offboarding", value: 23, color: CHART_COLORS.blue, href: "/checklist/offboarding" },
  { id: "hc-year-others", period: "year", segment: "others", value: 46, color: CHART_COLORS.green, href: "/employees" },
  { id: "hc-year-onboarding", period: "year", segment: "onboarding", value: 19, color: CHART_COLORS.yellow, href: "/checklist/onboarding" },
  { id: "hc-year-offboarding", period: "year", segment: "offboarding", value: 11, color: CHART_COLORS.blue, href: "/checklist/offboarding" },
  { id: "hc-month-others", period: "month", segment: "others", value: 8, color: CHART_COLORS.green, href: "/employees" },
  { id: "hc-month-onboarding", period: "month", segment: "onboarding", value: 5, color: CHART_COLORS.yellow, href: "/checklist/onboarding" },
  { id: "hc-month-offboarding", period: "month", segment: "offboarding", value: 2, color: CHART_COLORS.blue, href: "/checklist/offboarding" },
];

/** Labels: `home.range.<value>` via `tEnum`. */
export const PERFORMANCE_RANGE_OPTIONS = [
  { value: "3m", months: 3 },
  { value: "7m", months: 7 },
  { value: "12m", months: 12 },
] as const;

/** Labels: `home.headcount.period.<value>` via `tEnum`. */
export const HEADCOUNT_PERIOD_OPTIONS = ["all", "year", "month"] as const;
