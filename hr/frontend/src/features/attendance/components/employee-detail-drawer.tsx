// "Tafsilotlarni ko'rish" from the row menu: one employee's daily records inside the selected range (no reference — modest drawer).
import { useMemo } from "react";
import { Avatar, Drawer } from "@/components/ui";
import { DataTable, PersonCell, type DataTableColumn } from "@/components/shared";
import { employeeById } from "@/data/people";
import { useT } from "@/i18n";
import { formatDate, formatDateRange } from "@/lib/format";
import type { RecordFilters } from "../api/attendance-api";
import { useEmployeeRecords } from "../api/hooks";
import { formatDuration } from "../data/time";
import type { AttendanceRecord } from "../data/types";
import { ClockCell, StatusBadge } from "./cells";

/** A mark's selfie, small; opens full size in a new tab (same-origin address, signed-in session). */
function SelfieThumb({ src, label }: { src: string; label: string }) {
  return (
    <a href={src} target="_blank" rel="noreferrer" title={label} className="block size-9 shrink-0 overflow-hidden rounded-full bg-subtle">
      <img src={src} alt={label} className="size-full object-cover" loading="lazy" />
    </a>
  );
}

export interface EmployeeDetailDrawerProps {
  employeeId: string | null;
  filters: RecordFilters;
  onOpenChange: (open: boolean) => void;
}

export function EmployeeDetailDrawer({ employeeId, filters, onOpenChange }: EmployeeDetailDrawerProps) {
  const t = useT();
  const employee = employeeById(employeeId);
  const { data, isLoading } = useEmployeeRecords(employeeId, filters);
  const columns = useMemo<DataTableColumn<AttendanceRecord>[]>(
    () => [
      { id: "date", header: t("common.label.date"), accessor: "date", minWidth: 130, cell: (r) => <span className="whitespace-nowrap">{formatDate(r.date)}</span> },
      {
        id: "photo",
        header: t("attendance.table.photo"),
        cell: (r) => (
          <span className="flex items-center gap-1.5">
            {r.clockInPhoto ? <SelfieThumb src={r.clockInPhoto} label={t("attendance.photo.in")} /> : null}
            {r.clockOutPhoto ? <SelfieThumb src={r.clockOutPhoto} label={t("attendance.photo.out")} /> : null}
            {!r.clockInPhoto && !r.clockOutPhoto ? <span className="text-ink-3">—</span> : null}
          </span>
        ),
      },
      { id: "clockIn", header: t("attendance.table.clockIn"), accessor: "clockIn", cell: (r) => <ClockCell time={r.clockIn} /> },
      { id: "clockOut", header: t("attendance.table.clockOut"), accessor: "clockOut", cell: (r) => <ClockCell time={r.clockOut} /> },
      { id: "logged", header: t("attendance.table.loggedTime"), accessor: "loggedMin", cell: (r) => formatDuration(r.loggedMin) },
      { id: "paid", header: t("attendance.table.paidTime"), accessor: "paidMin", cell: (r) => formatDuration(r.paidMin) },
      { id: "status", header: t("common.label.status"), accessor: "status", cell: (r) => <StatusBadge status={r.status} /> },
    ],
    [t],
  );
  return (
    <Drawer open={Boolean(employeeId)} onOpenChange={onOpenChange} size="lg" title={t("attendance.drawer.title")} description={formatDateRange(filters.from, filters.to)}>
      {employee ? (
        <div className="flex flex-col gap-6">
          <PersonCell name={employee.name} secondary={`${employee.jobTitle} · ${employee.office}`} avatar={<Avatar name={employee.name} tint={employee.avatarTint} size="md" />} />
          <DataTable columns={columns} data={data ?? []} loading={isLoading} density="sm" footer="pages" defaultPageSize={10} entityLabel={t("common.label.days")} minWidth={620} aria-label={t("attendance.table.ariaPerson", { name: employee.name })} />
        </div>
      ) : null}
    </Drawer>
  );
}
