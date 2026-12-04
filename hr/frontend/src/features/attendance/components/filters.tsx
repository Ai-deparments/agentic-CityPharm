// The 4-field filter row shared by the three list pages: date range + "Barcha yozuvlar" + "Barcha joylashuvlar" + "Barcha holatlar" (frames 45, 48, 49).
import { useMemo } from "react";
import { DateRangePicker, Select, type DateRangeValue } from "@/components/ui";
import { FilterBar, FilterItem } from "@/components/shared";
import { tEnum, useT } from "@/i18n";
import { namesOf, useDirectory } from "@/lib/directory";
import { RECORD_KINDS, RECORD_STATUSES, type RecordKind, type RecordStatus } from "../data/types";

export interface AttendanceFilterState {
  range: DateRangeValue;
  kind: RecordKind | "";
  location: string;
  status: RecordStatus | "";
}

export interface AttendanceFiltersProps {
  value: AttendanceFilterState;
  onChange: (next: AttendanceFilterState) => void;
}

export function AttendanceFilters({ value, onChange }: AttendanceFiltersProps) {
  const t = useT();
  // Clock-in places are the company's offices (the page clocks in at the person's own office).
  const PLACES = namesOf(useDirectory().offices);
  const kindOptions = useMemo(() => [{ value: "" as const, label: t("attendance.filter.allRecords") }, ...RECORD_KINDS.map((kind) => ({ value: kind, label: tEnum("attendance.kind", kind) }))], [t]);
  const locationOptions = useMemo(() => [{ value: "", label: t("attendance.filter.allLocations") }, ...PLACES.map((place) => ({ value: place, label: place }))], [t, PLACES]);
  const statusOptions = useMemo(() => [{ value: "" as const, label: t("common.label.allStatus") }, ...RECORD_STATUSES.map((status) => ({ value: status, label: tEnum("attendance.status", status) }))], [t]);
  return (
    <FilterBar>
      <FilterItem grow minWidth={300}>
        <DateRangePicker aria-label={t("common.date.dateRange")} value={value.range} onChange={(range) => range && onChange({ ...value, range })} />
      </FilterItem>
      <FilterItem width={196}>
        <Select aria-label={t("attendance.filter.recordType")} options={kindOptions} value={value.kind} onValueChange={(kind) => onChange({ ...value, kind })} />
      </FilterItem>
      <FilterItem width={216}>
        <Select aria-label={t("attendance.filter.location")} options={locationOptions} value={value.location} onValueChange={(location) => onChange({ ...value, location })} />
      </FilterItem>
      <FilterItem width={196}>
        <Select aria-label={t("common.label.status")} options={statusOptions} value={value.status} onValueChange={(status) => onChange({ ...value, status })} />
      </FilterItem>
    </FilterBar>
  );
}
