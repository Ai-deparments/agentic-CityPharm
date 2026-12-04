import { CHART_COLORS, CHART_PALETTE } from "@/components/shared/charts";
import { allEmployees } from "@/lib/directory";
import { t, tEnum } from "@/i18n";
import { formatInteger, formatPercent } from "@/lib/format";
import { listEmployeeProfiles, listResignations } from "../../api/reports-api";
import type { EmployeeProfileRow, ResignationRow } from "../../data/types";
import { col, dateCol, defineReport, employeeCount, monthBuckets, personColumns, statusCol } from "./define-report";

const profile = personColumns<EmployeeProfileRow>();
const resignation = personColumns<ResignationRow>();

/** The company's active headcount (the people this account sees), the denominator of the monthly turnover rate. */
const headcount = () => Math.max(1, allEmployees().filter((e) => e.status !== "ON_LEAVE").length);

const employmentTypeCol = <T extends EmployeeProfileRow | ResignationRow>() =>
  col<T>("employmentType", t("reports.column.employmentType"), (row) => tEnum("common.employmentType", row.employmentType));

export const headcountReport = defineReport<EmployeeProfileRow>({
  key: "headcount",
  title: t("reports.headcount.title"),
  crumb: t("reports.headcount.crumb"),
  headerPlacement: "card",
  filters: ["type", "gender", "department", "job", "office"],
  fetch: (filters) => listEmployeeProfiles({ filters }),
  columns: () => [
    profile.name,
    profile.employeeNo,
    col("department", t("common.label.department"), (row) => row.department),
    employmentTypeCol<EmployeeProfileRow>(),
    col("office", t("common.label.office"), (row) => row.office),
    col("jobTitle", t("common.label.jobTitle"), (row) => row.jobTitle),
    statusCol(),
  ],
  chart: (rows) => ({
    kind: "donut",
    showShare: false,
    // The departments the rows carry, each in the next colour of the fixed palette.
    data: Array.from(new Set(rows.map((row) => row.department).filter(Boolean))).sort().map((name, i) => ({
      name,
      color: CHART_PALETTE[i % CHART_PALETTE.length] ?? CHART_COLORS.navy,
      value: rows.filter((row) => row.department === name).length,
    })),
  }),
  summary: (rows) => [
    { label: t("reports.summary.headcount"), value: formatInteger(rows.length) },
    { label: t("reports.summary.fulltime"), value: formatInteger(rows.filter((row) => row.employmentType === "Fulltime").length) },
    { label: t("reports.summary.departments"), value: formatInteger(new Set(rows.map((row) => row.department)).size) },
    { label: t("reports.summary.offices"), value: formatInteger(new Set(rows.map((row) => row.office)).size) },
  ],
  minWidth: 1040,
  entityLabel: t("reports.entity.employees"),
});

export const onboardingReport = defineReport<EmployeeProfileRow>({
  key: "onboarding",
  title: t("reports.onboarding.title"),
  crumb: t("reports.onboarding.title"),
  headerPlacement: "card",
  filters: ["range", "status", "type", "department", "office"],
  defaultRange: { from: `${new Date().getFullYear()}-01-01`, to: `${new Date().getFullYear()}-12-31` },
  fetch: (filters) => listEmployeeProfiles({ filters, rangeField: "joinDate" }),
  columns: () => [
    profile.name,
    profile.employeeNo,
    col("department", t("common.label.department"), (row) => row.department),
    col("jobTitle", t("common.label.jobTitle"), (row) => row.jobTitle),
    employmentTypeCol<EmployeeProfileRow>(),
    dateCol("joinDate", t("reports.column.joinDate"), (row) => row.joinDate, { width: 150 }),
    col("office", t("common.label.office"), (row) => row.office),
  ],
  chart: (rows, filters) => ({ kind: "bar", unit: "count", data: monthBuckets(rows, filters.range, (row) => row.joinDate) }),
  summary: (rows) => [
    { label: t("reports.summary.joined"), value: employeeCount(rows.length) },
    { label: t("reports.summary.stillOnboarding"), value: formatInteger(rows.filter((row) => row.status === "ON_BOARDING").length) },
    { label: t("reports.summary.onProbation"), value: formatInteger(rows.filter((row) => row.status === "PROBATION").length) },
  ],
  minWidth: 1040,
  entityLabel: t("reports.entity.employees"),
});

export const offboardingReport = defineReport<ResignationRow>({
  key: "offboarding",
  title: t("reports.offboarding.title"),
  crumb: t("reports.offboarding.title"),
  headerPlacement: "card",
  filters: ["range", "reason", "type", "department", "office"],
  defaultRange: { from: `${new Date().getFullYear()}-01-01`, to: `${new Date().getFullYear()}-12-31` },
  fetch: (filters) => listResignations(filters, "resignationDate"),
  columns: () => [
    resignation.name,
    resignation.employeeNo,
    col("department", t("common.label.department"), (row) => row.department),
    col("jobTitle", t("common.label.jobTitle"), (row) => row.jobTitle),
    employmentTypeCol<ResignationRow>(),
    dateCol("resignationDate", t("reports.column.resignationDate"), (row) => row.resignationDate, { width: 160 }),
    dateCol("lastWorkingDate", t("reports.column.lastWorkingDate"), (row) => row.lastWorkingDate, { width: 170 }),
  ],
  chart: (rows, filters) => ({ kind: "bar", unit: "count", data: monthBuckets(rows, filters.range, (row) => row.resignationDate) }),
  summary: (rows) => [
    { label: t("reports.summary.offboarded"), value: employeeCount(rows.length) },
    { label: t("reports.summary.resignations"), value: formatInteger(rows.filter((row) => row.reason === "Resignation").length) },
    { label: t("reports.summary.contractsEnded"), value: formatInteger(rows.filter((row) => row.reason === "Contract Ended").length) },
  ],
  minWidth: 1080,
  entityLabel: t("reports.entity.employees"),
});

export const turnoverReport = defineReport<ResignationRow>({
  key: "turnover",
  title: t("reports.turnover.title"),
  crumb: t("reports.turnover.title"),
  headerPlacement: "page",
  cardTitle: t("reports.turnover.cardTitle"),
  filters: ["range", "status", "type", "department"],
  defaultRange: { from: `${new Date().getFullYear()}-01-01`, to: `${new Date().getFullYear()}-12-31` },
  fetch: (filters) => listResignations(filters, "resignationDate"),
  columns: () => [
    resignation.name,
    resignation.employeeNo,
    col("department", t("common.label.department"), (row) => row.department),
    col("jobTitle", t("common.label.jobTitle"), (row) => row.jobTitle),
    employmentTypeCol<ResignationRow>(),
    col("lengthOfService", t("reports.column.lengthOfService"), (row) => row.lengthOfService, { minWidth: 200 }),
    dateCol("joinDate", t("reports.column.joinDate"), (row) => row.joinDate, { width: 150 }),
    dateCol("resignationDate", t("reports.column.resignationDate"), (row) => row.resignationDate, { width: 160 }),
  ],
  chart: (rows, filters) => ({
    kind: "bar",
    unit: "percent",
    data: monthBuckets(rows, filters.range, (row) => row.resignationDate).map((month) => ({
      label: month.label,
      value: Math.round((month.value / headcount()) * 1000) / 10,
    })),
  }),
  summary: (rows) => [
    { label: t("reports.summary.resigned"), value: employeeCount(rows.length) },
    { label: t("reports.summary.turnoverRate"), value: formatPercent(Math.round((rows.length / headcount()) * 1000) / 10) },
    { label: t("reports.summary.activeEmployees"), value: formatInteger(headcount()) },
  ],
  minWidth: 1240,
  entityLabel: t("reports.entity.employees"),
});
