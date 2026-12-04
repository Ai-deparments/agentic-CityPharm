import { DateRangePicker, Select, type SelectOption } from "@/components/ui";
import { FilterBar, FilterItem } from "@/components/shared";
import { EMPLOYMENT_TYPES, type EmployeeStatus } from "@/data/people";
import { namesOf, useDirectory, type Directory } from "@/lib/directory";
import { t, tEnum } from "@/i18n";
import { OFFBOARDING_REASONS, type FilterKind, type ReportFilters } from "../data/types";

const EMPLOYEE_STATUSES: readonly EmployeeStatus[] = ["ACTIVE", "ON_BOARDING", "PROBATION", "ON_LEAVE"];

/** "All …" first, then every value with its display label (the value itself when the list is already human-readable). */
const options = <V extends string>(values: readonly V[], allLabel: string, label: (value: V) => string = (value) => value): SelectOption[] => [
  { value: "", label: allLabel },
  ...values.map((value) => ({ value, label: label(value) })),
];

const STATUS_OPTIONS = options(EMPLOYEE_STATUSES, t("common.label.allStatus"), (status) => tEnum("common.employeeStatus", status));
const TYPE_OPTIONS = options(EMPLOYMENT_TYPES, t("common.label.allTypes"), (type) => tEnum("common.employmentType", type));
const GENDER_OPTIONS = options(["Female", "Male"] as const, t("reports.filter.allGenders"), (gender) => tEnum("reports.gender", gender));
const REASON_OPTIONS = options(OFFBOARDING_REASONS, t("reports.filter.allReasons"), (reason) => tEnum("reports.reason", reason));

/** The selects; departments, job titles and offices are the company's own (from the directory). */
const selectsFor = (directory: Directory): Record<Exclude<FilterKind, "range">, { label: string; options: SelectOption[] }> => ({
  status: { label: t("common.label.status"), options: STATUS_OPTIONS },
  type: { label: t("reports.filter.employmentType"), options: TYPE_OPTIONS },
  department: { label: t("common.label.department"), options: options(namesOf(directory.departments), t("common.label.allDepartments")) },
  job: { label: t("common.label.jobTitle"), options: options(namesOf(directory.jobTitles), t("reports.filter.allJobs")) },
  office: { label: t("common.label.office"), options: options(namesOf(directory.offices), t("common.label.allOffices")) },
  gender: { label: t("reports.filter.gender"), options: GENDER_OPTIONS },
  reason: { label: t("reports.filter.reason"), options: REASON_OPTIONS },
});

/**
 * Narrowest width (px) at which each "All …" label still fits at 14 px (label + 70 px of padding, gap and chevron),
 * so Uzbek labels never truncate. The Employee Data card (724 px) must hold four of them in one row.
 */
const SELECT_MIN_WIDTH: Record<Exclude<FilterKind, "range">, number> = {
  status: 170,
  type: 156,
  department: 175,
  job: 169,
  office: 161,
  gender: 159,
  reason: 176,
};

export interface ReportFiltersBarProps {
  kinds: readonly FilterKind[];
  value: ReportFilters;
  onChange: (next: ReportFilters) => void;
}

/** Filter row of a report card: optional date range (grows) + "All …" selects (frames 98–106). */
export function ReportFiltersBar({ kinds, value, onChange }: ReportFiltersBarProps) {
  const SELECTS = selectsFor(useDirectory());
  const hasRange = kinds.includes("range");
  const selectCount = kinds.filter((kind) => kind !== "range").length;
  return (
    <FilterBar aria-label={t("reports.page.filtersAria")}>
      {kinds.map((kind) => {
        if (kind === "range") {
          return (
            <FilterItem key={kind} grow minWidth={260}>
              <DateRangePicker aria-label={t("common.date.dateRange")} value={value.range} onChange={(range) => onChange({ ...value, range })} />
            </FilterItem>
          );
        }
        const config = SELECTS[kind];
        // Next to a date range the selects are fixed (the range takes the rest, frames 101, 103, 104); without one they share the row
        // equally (frames 102, 105, 106). Each select is at least as wide as its own "All …" label needs.
        const fixed = Math.max(selectCount > 3 ? 160 : 180, SELECT_MIN_WIDTH[kind]);
        return (
          <FilterItem key={kind} grow={!hasRange} minWidth={hasRange ? undefined : SELECT_MIN_WIDTH[kind]} width={hasRange ? fixed : undefined}>
            <Select aria-label={config.label} options={config.options} value={value[kind]} onValueChange={(next) => onChange({ ...value, [kind]: next })} />
          </FilterItem>
        );
      })}
    </FilterBar>
  );
}
