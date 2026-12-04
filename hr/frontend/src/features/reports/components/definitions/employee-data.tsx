import { Briefcase, CalendarDays, User, Users } from "lucide-react";
import { CHART_COLORS } from "@/components/shared/charts";
import { t, tEnum } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { listEmployeeProfiles } from "../../api/reports-api";
import type { ChartSpec, EmployeeProfileRow, FilterKind } from "../../data/types";
import { tenureShort } from "../../lib/duration";
import { col, dateCol, defineReport, employeeCount, percentLabel, personColumns, share, statusCol } from "./define-report";

const AGE_BANDS = [
  { name: "18–30", color: CHART_COLORS.violet, test: (age: number) => age <= 30 },
  { name: "31–50", color: CHART_COLORS.teal, test: (age: number) => age >= 31 && age <= 50 },
  { name: "51–60", color: CHART_COLORS.orange, test: (age: number) => age >= 51 && age <= 60 },
  { name: "61+", color: CHART_COLORS.yellow, test: (age: number) => age >= 61 },
] as const;

const TENURE_BANDS = [
  { name: t("reports.employeeData.band.under1"), color: CHART_COLORS.violet, test: (months: number) => months < 12 },
  { name: t("reports.employeeData.band.1to3"), color: CHART_COLORS.teal, test: (months: number) => months >= 12 && months < 36 },
  { name: t("reports.employeeData.band.3to5"), color: CHART_COLORS.orange, test: (months: number) => months >= 36 && months < 60 },
  { name: t("reports.employeeData.band.over5"), color: CHART_COLORS.yellow, test: (months: number) => months >= 60 },
] as const;

const bandChart = (rows: readonly EmployeeProfileRow[], bands: typeof AGE_BANDS | typeof TENURE_BANDS, pick: (row: EmployeeProfileRow) => number): ChartSpec => ({
  kind: "donut",
  showShare: true,
  data: bands.map((band) => ({ name: band.name, color: band.color, value: rows.filter((row) => band.test(pick(row))).length })),
});

const genderChart = (rows: readonly EmployeeProfileRow[]): ChartSpec => ({
  kind: "donut",
  showShare: true,
  data: [
    { name: tEnum("reports.gender", "Male"), color: CHART_COLORS.teal, value: rows.filter((row) => row.gender === "Male").length },
    { name: tEnum("reports.gender", "Female"), color: CHART_COLORS.blue, value: rows.filter((row) => row.gender === "Female").length },
  ],
});

const average = (values: readonly number[]) => (values.length ? Math.round(values.reduce((sum, value) => sum + value, 0) / values.length) : 0);

const base = personColumns<EmployeeProfileRow>();
const department = col<EmployeeProfileRow>("department", t("common.label.department"), (row) => row.department);
const jobTitle = col<EmployeeProfileRow>("jobTitle", t("common.label.jobTitle"), (row) => row.jobTitle);
const age = col<EmployeeProfileRow>("age", t("reports.column.age"), (row) => row.age, { width: 70 });

const COLUMNS = {
  age: [base.name, base.employeeNo, department, jobTitle, age, statusCol<EmployeeProfileRow>()],
  gender: [
    base.name,
    base.employeeNo,
    department,
    jobTitle,
    col<EmployeeProfileRow>("gender", t("reports.column.gender"), (row) => tEnum("reports.gender", row.gender), { width: 90 }),
    statusCol<EmployeeProfileRow>(),
  ],
  birthday: [base.name, base.employeeNo, department, jobTitle, dateCol<EmployeeProfileRow>("birthDate", t("reports.column.birthDate"), (row) => row.birthDate, { width: 140 }), age],
  tenure: [
    base.name,
    base.employeeNo,
    jobTitle,
    dateCol<EmployeeProfileRow>("joinDate", t("reports.column.joinDate"), (row) => row.joinDate, { width: 150 }),
    col<EmployeeProfileRow>("tenure", t("reports.column.lengthOfService"), (row) => row.tenureMonths, { cell: (row) => row.tenureLabel, minWidth: 150 }),
  ],
} as const;

const FILTERS: Record<string, readonly FilterKind[]> = {
  age: ["status", "type", "department", "job"],
  gender: ["status", "type", "department", "job"],
  birthday: ["range", "department", "job"],
  tenure: ["status", "type", "department", "job"],
};

export const employeeDataFilters = (tab: string) => FILTERS[tab] ?? FILTERS.age!;

export const employeeDataReport = defineReport<EmployeeProfileRow>({
  key: "employee-data",
  title: t("reports.employeeData.title"),
  crumb: t("reports.employeeData.crumb"),
  headerPlacement: "page",
  filters: ["status", "type", "department", "job"],
  defaultRange: { from: "2023-01-01", to: "2023-03-31" },
  tabs: [
    { value: "age", label: t("reports.employeeData.tab.age"), icon: <User />, cardTitle: t("reports.employeeData.card.age") },
    { value: "gender", label: t("reports.employeeData.tab.gender"), icon: <Users />, cardTitle: t("reports.employeeData.card.gender") },
    { value: "birthday", label: t("reports.employeeData.tab.birthday"), icon: <CalendarDays />, cardTitle: t("reports.employeeData.card.birthday") },
    { value: "tenure", label: t("reports.employeeData.tab.tenure"), icon: <Briefcase />, cardTitle: t("reports.employeeData.card.tenure") },
  ],
  fetch: (filters, tab) => listEmployeeProfiles({ filters, rangeField: tab === "birthday" ? "birthDate" : undefined }),
  columns: (tab) => COLUMNS[tab as keyof typeof COLUMNS] ?? COLUMNS.age,
  chart: (rows, _filters, tab) => {
    if (tab === "age") return bandChart(rows, AGE_BANDS, (row) => row.age);
    if (tab === "gender") return genderChart(rows);
    if (tab === "tenure") return bandChart(rows, TENURE_BANDS, (row) => row.tenureMonths);
    return null;
  },
  summary: (rows, tab) => {
    const total = rows.length;
    if (tab === "gender") {
      const female = rows.filter((row) => row.gender === "Female").length;
      return [
        { label: t("reports.summary.employees"), value: formatInteger(total) },
        { label: t("reports.summary.female"), value: percentLabel(share(female, total)) },
        { label: t("reports.summary.male"), value: percentLabel(share(total - female, total)) },
      ];
    }
    if (tab === "birthday") {
      return [
        { label: t("reports.summary.birthdaysInRange"), value: formatInteger(total) },
        { label: t("reports.summary.averageAge"), value: formatInteger(average(rows.map((row) => row.age))) },
      ];
    }
    if (tab === "tenure") {
      return [
        { label: t("reports.summary.employees"), value: formatInteger(total) },
        { label: t("reports.summary.averageTenure"), value: tenureShort(average(rows.map((row) => row.tenureMonths))) },
        { label: t("reports.summary.over3Years"), value: employeeCount(rows.filter((row) => row.tenureMonths >= 36).length) },
      ];
    }
    const ages = rows.map((row) => row.age);
    return [
      { label: t("reports.summary.employees"), value: formatInteger(total) },
      { label: t("reports.summary.averageAge"), value: formatInteger(average(ages)) },
      { label: t("reports.summary.youngest"), value: ages.length ? formatInteger(Math.min(...ages)) : "-" },
      { label: t("reports.summary.oldest"), value: ages.length ? formatInteger(Math.max(...ages)) : "-" },
    ];
  },
  entityLabel: t("reports.entity.employees"),
});
