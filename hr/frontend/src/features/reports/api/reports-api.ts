// Typed async services for the Reports module: /api/hr/reports/<name> (hrapp/apps/hr/core_views.py) sends every row
// the caller may see; the filter bar's selects and date range are applied here, as before.
import { getMonth, getYear, isWithinInterval, parseISO } from "date-fns";
import { t } from "@/i18n";
import { get } from "@/lib/http";
import { tintFor } from "@/components/ui/avatar";
import type { PersonWire } from "@/features/home/api/home-api";
import { tenureShort } from "../lib/duration";
import { REPORT_CATALOGUE, type ReportCard } from "../data/catalogue";
import type {
  DateRange,
  EmployeeProfileRow,
  PersonRow,
  PipelineRow,
  ReportFilters,
  ResignationRow,
  TimeOffBalanceRow,
  TimeOffScheduleRow,
} from "../data/types";

const rows = async <T,>(name: string) => (await get<{ items: T[] }>(`reports/${name}`)).items;

/** Birth date, age and gender are personal data of the employees module: null until it supplies them. */
type ProfileWire = PersonWire & { tenureMonths: number; birthDate: string | null; age: number | null; gender: PersonRow["gender"] | null };

const toPerson = (row: PersonWire): Omit<PersonRow, "gender"> => ({
  id: String(row.id),
  employeeId: String(row.id),
  employeeNo: row.legacyId ?? String(row.id),
  name: row.name,
  email: row.email,
  avatarTint: tintFor(row.name),
  department: row.department,
  jobTitle: row.jobTitle,
  office: row.office,
  status: row.status,
  employmentType: row.employmentType,
});

const toProfile = (row: ProfileWire): EmployeeProfileRow => ({
  ...toPerson(row),
  gender: row.gender as PersonRow["gender"], // null = not known: the gender cell and chart read it as neither
  age: row.age ?? 0,
  birthDate: row.birthDate ?? "",
  joinDate: row.joinDate ?? "",
  tenureMonths: row.tenureMonths,
  tenureLabel: tenureShort(row.tenureMonths),
});

export const reportKeys = {
  all: ["reports"] as const,
  catalogue: () => ["reports", "catalogue"] as const,
  rows: (report: string, tab: string, filters: ReportFilters) => ["reports", report, tab, filters] as const,
};

/** The catalogue is the product's own list of reports (static), not company data. */
export async function listReportCatalogue(): Promise<ReportCard[]> {
  return [...REPORT_CATALOGUE];
}

/** The select filters every per-employee report shares. `""` = all. */
export function matchesPerson(row: PersonRow, filters: ReportFilters): boolean {
  return (
    (!filters.status || row.status === filters.status) &&
    (!filters.type || row.employmentType === filters.type) &&
    (!filters.department || row.department === filters.department) &&
    (!filters.job || row.jobTitle === filters.job) &&
    (!filters.office || row.office === filters.office) &&
    (!filters.gender || row.gender === filters.gender)
  );
}

export const inRange = (date: string, range: DateRange | null) =>
  !range || isWithinInterval(parseISO(date), { start: parseISO(range.from), end: parseISO(range.to) });

/** Month/day of `date` falls inside the range, whatever the year (birthdays, anniversaries). */
export function inRangeIgnoringYear(date: string, range: DateRange | null): boolean {
  if (!range) return true;
  const from = parseISO(range.from);
  const to = parseISO(range.to);
  const target = parseISO(date);
  for (let year = getYear(from); year <= getYear(to); year += 1) {
    const candidate = new Date(year, getMonth(target), target.getDate());
    if (isWithinInterval(candidate, { start: from, end: to })) return true;
  }
  return false;
}

export interface PersonQuery {
  filters: ReportFilters;
  /** Which date the range applies to. Omit to ignore the range. */
  rangeField?: "joinDate" | "birthDate";
}

export async function listEmployeeProfiles({ filters, rangeField }: PersonQuery): Promise<EmployeeProfileRow[]> {
  const all = (await rows<ProfileWire>("employee-profiles")).map(toProfile);
  return all.filter(
    (row) =>
      matchesPerson(row, filters) &&
      (rangeField === "joinDate" ? row.joinDate !== "" && inRange(row.joinDate, filters.range) : true) &&
      // the birthday list is made of birth dates: a person without one is not on it
      (rangeField === "birthDate" ? row.birthDate !== "" && inRangeIgnoringYear(row.birthDate, filters.range) : true),
  );
}

export async function listResignations(filters: ReportFilters, rangeField: "resignationDate" | "lastWorkingDate"): Promise<ResignationRow[]> {
  const all = await rows<ResignationRow>("resignations");
  return all.filter((row) => matchesPerson(row, filters) && (!filters.reason || row.reason === filters.reason) && inRange(row[rangeField], filters.range));
}

export async function listTimeOffBalances(filters: ReportFilters): Promise<TimeOffBalanceRow[]> {
  const all = await rows<TimeOffBalanceRow>("time-off-balances");
  return all.filter((row) => matchesPerson(row, filters));
}

export async function listTimeOffSchedule(filters: ReportFilters): Promise<TimeOffScheduleRow[]> {
  const all = await rows<TimeOffScheduleRow>("time-off-schedule");
  return all.filter((row) => matchesPerson(row, filters) && inRange(row.from, filters.range));
}

export async function listPipeline(filters: ReportFilters): Promise<PipelineRow[]> {
  const all = await rows<PipelineRow>("pipeline");
  return all.filter(
    (row) =>
      (!filters.department || row.department === filters.department) &&
      (!filters.office || row.office === filters.office) &&
      (!filters.job || row.jobTitle === filters.job) &&
      inRange(row.openedAt, filters.range),
  );
}

/** Builds the CSV of the rows on screen and hands it to the browser as a download (no second request). */
export async function exportReport(fileName: string, table: readonly (readonly string[])[]): Promise<{ fileName: string; rows: number }> {
  const escape = (cell: string) => (/[",\n]/.test(cell) ? `"${cell.replace(/"/g, '""')}"` : cell);
  const csv = table.map((line) => line.map(escape).join(",")).join("\n");
  try {
    const blob = new Blob([`﻿${csv}`], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = fileName;
    anchor.rel = "noopener";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    console.error("Report download failed", error);
    throw new Error(t("reports.error.exportFailed"));
  }
  return { fileName, rows: Math.max(0, table.length - 1) };
}
