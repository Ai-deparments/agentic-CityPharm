// Frames 48 and 49: Team Attendance ("5 ta natija" footer) and Employee Attendance (full pagination) share one table.
import { useMemo, useState } from "react";
import { endOfMonth, format, isWeekend, parseISO, subDays } from "date-fns";
import { useSearchParams } from "react-router";
import { toast } from "sonner";
import { Alert, Avatar, Card, Pagination } from "@/components/ui";
import { DataTable, EmptyState, Page, PageHeader, PersonCell, type DataTableColumn } from "@/components/shared";
import { tEnum, useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import { useApproveEmployee, useEmployeeAttendance } from "../api/hooks";
import { DEFAULT_RANGE, TODAY_ISO } from "../data/dates";
import { formatDuration } from "../data/time";
import type { EmployeeAttendanceRow } from "../data/types";
import { StatusBadge } from "../components/cells";
import { DavomatCard } from "@/features/grafik/cards";
import { EmployeeDetailDrawer } from "../components/employee-detail-drawer";
import { EmployeeRowActions } from "../components/employee-row-actions";
import { AttendanceFilters, type AttendanceFilterState } from "../components/filters";

/** The server's employment types → the keys of `common.employmentType`. */
const TYPE_LABEL: Record<string, string> = { FULLTIME: "Fulltime", PARTTIME: "Parttime", CONTRACTOR: "Contractor" };

const PAGE_SIZE = 8;

/** "2026-10" → that month's first day … its last (today at most); anything else → null. */
const monthRange = (month: string | null) => {
  if (!month || !/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) return null;
  const first = parseISO(`${month}-01`);
  const last = format(endOfMonth(first), "yyyy-MM-dd");
  if (`${month}-01` > TODAY_ISO) return null;
  return { from: `${month}-01`, to: last < TODAY_ISO ? last : TODAY_ISO };
};

/** The day column shows the last completed working day of the range (today only fills in after a clock-out). */
const dayColumnDate = (to: string) => {
  let day = parseISO(to);
  if (to === TODAY_ISO) day = subDays(day, 1);
  while (isWeekend(day)) day = subDays(day, 1);
  return format(day, "yyyy-MM-dd");
};

export interface EmployeeAttendancePageProps {
  scope: "team" | "all";
}

export function EmployeeAttendancePage({ scope }: EmployeeAttendancePageProps) {
  const t = useT();
  // ?employee=<ref>&month=YYYY-MM (a link from the employees' rating) opens that person's records of that month at once
  const [params, setParams] = useSearchParams();
  const [filters, setFilters] = useState<AttendanceFilterState>(() => ({ range: monthRange(params.get("month")) ?? DEFAULT_RANGE, kind: "", location: "", status: "" }));
  const [selected, setSelected] = useState<string[]>([]);
  const [viewing, setViewing] = useState<string | null>(() => params.get("employee"));
  const [page, setPage] = useState(1);

  const rangeFilters = useMemo(() => ({ from: filters.range.from, to: filters.range.to, kind: filters.kind, location: filters.location, status: filters.status }), [filters]);
  const day = dayColumnDate(filters.range.to);
  const { data, isLoading } = useEmployeeAttendance({ scope, day, ...rangeFilters });
  const approve = useApproveEmployee();
  const dayLabel = formatDate(day);

  const handleApprove = (row: EmployeeAttendanceRow) =>
    approve.mutate(
      { employeeId: row.employeeId, filters: rangeFilters },
      {
        onSuccess: (count) => toast.success(t("attendance.approve.success"), { description: t("attendance.approve.description", { count, name: row.name || t("attendance.approve.employeeFallback") }) }),
        onError: (error) => toast.error(t("attendance.approve.error"), { description: error.message }),
      },
    );

  const columns = useMemo<DataTableColumn<EmployeeAttendanceRow>[]>(
    () => [
      {
        id: "name",
        header: t("attendance.table.employeeName"),
        accessor: (r) => r.name,
        minWidth: 200,
        cell: (r) => (r.name ? <PersonCell name={r.name} secondary={r.email} avatar={<Avatar name={r.name} tint={r.avatarTint} size="sm" />} /> : "-"),
      },
      { id: "type", header: t("attendance.table.employeeType"), accessor: (r) => r.employmentType, minWidth: 135, cell: (r) => tEnum("common.employmentType", TYPE_LABEL[r.employmentType] ?? r.employmentType) },
      { id: "paid", header: t("attendance.table.paidPerSchedule"), minWidth: 200, cell: (r) => `${formatDuration(r.paidMin)} / ${formatDuration(r.workScheduleMin)}` },
      { id: "overtime", header: t("attendance.table.overtime"), accessor: "overtimeMin", minWidth: 120, className: "whitespace-nowrap", cell: (r) => formatDuration(r.overtimeMin) },
      { id: "status", header: t("common.label.status"), minWidth: 120, cell: (r) => <StatusBadge status={r.status === "PENDING" || r.status === null ? null : r.status} /> },
      { id: "day", header: dayLabel, minWidth: 100, className: "whitespace-nowrap", cell: (r) => formatDuration(r.dayMin) },
      {
        id: "action",
        header: t("common.label.action"),
        align: "right",
        minWidth: 90,
        cell: (r) => <EmployeeRowActions row={r} name={r.name} onView={(row) => setViewing(row.employeeId)} onApprove={handleApprove} />,
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [dayLabel, rangeFilters, t],
  );

  const rows = data ?? [];
  const isTeam = scope === "team";
  const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const safePage = Math.min(page, pageCount);
  const teamRows = isTeam ? rows.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE) : rows;

  return (
    <Page>
      <PageHeader title={isTeam ? t("attendance.team.title") : t("attendance.employee.title")} subtitle={isTeam ? t("attendance.team.subtitle") : t("attendance.employee.subtitle")} />
      {isTeam ? null : <DavomatCard href="" />}
      <Card className="flex flex-col gap-6">
        <Alert>{t("attendance.banner.editWindow")}</Alert>
        <AttendanceFilters value={filters} onChange={(next) => { setFilters(next); setPage(1); }} />
        <DataTable
          columns={columns}
          data={isTeam ? teamRows : rows}
          loading={isLoading}
          selectable
          selectedIds={selected}
          onSelectedIdsChange={setSelected}
          footer={isTeam ? "none" : "full"}
          defaultPageSize={PAGE_SIZE}
          minWidth={1000}
          entityLabel={t("common.pagination.entries")}
          aria-label={isTeam ? t("attendance.table.ariaTeam") : t("attendance.table.ariaEmployee")}
          empty={<EmptyState size="sm" title={t("attendance.empty.title")} description={t("attendance.empty.description")} />}
        />
        {isTeam && !isLoading && rows.length > 0 ? (
          <div className="-mt-0 flex flex-wrap items-center justify-between gap-4">
            <Pagination page={safePage} pageCount={pageCount} onPageChange={setPage} />
            <p className="text-xs font-medium text-ink" aria-live="polite">
              {t("common.pagination.result", { count: rows.length })}
            </p>
          </div>
        ) : null}
      </Card>
      <EmployeeDetailDrawer employeeId={viewing} filters={rangeFilters} onOpenChange={(open) => {
        if (open) return;
        setViewing(null);
        if (params.has("employee")) {                       // closed: the link's person does not reopen on the next visit
          const next = new URLSearchParams(params);
          next.delete("employee");
          next.delete("month");
          setParams(next, { replace: true });
        }
      }} />
    </Page>
  );
}
