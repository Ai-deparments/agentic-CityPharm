// The Team / Employee Time Off card (frames 36–39): heading, search, Download CSV, optional list ↔ calendar switch, filters, table.
import { useMemo, useState, type ReactNode } from "react";
import { Check, FileDown, LayoutGrid, List, X } from "lucide-react";
import { toast } from "sonner";
import { employeeById, employeeOr } from "@/lib/directory";
import { Avatar, Button, Card, IconButton, SearchInput, SegmentedControl } from "@/components/ui";
import { ConfirmDialog, DataTable, EmptyState, PageHeader, PersonCell, type DataTableColumn, fromOdooLive } from "@/components/shared";
import { useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import { typeMap, useLeaveTypes, useRequests, useSetRequestStatus, useSetRequestsStatus } from "../api/queries";
import type { RequestScope } from "../api/time-off-api";
import type { RequestStatus, TimeOffRequest } from "../data/types";
import { downloadCsv } from "../lib/csv";
import { DEFAULT_MONTH, DEFAULT_RANGE, daysLabel, monthRange } from "../lib/dates";
import { AttachmentCell, RequestFilters, RequestStatusBadge, statusLabel, type RequestFilterValue } from "./request-cells";
import { RequestDetailDrawer } from "./request-detail-drawer";
import { TeamCalendar } from "./team-calendar";

type View = "list" | "calendar";

interface RequestsCardProps {
  title: string;
  /** File name of the CSV export (file names are not localized). */
  csvName: string;
  scope: RequestScope;
  /** Shows the list / calendar switch (Team Time Off only). */
  withCalendar?: boolean;
  /** HR's «Soʻrovlar» (03.12): the waiting requests first, each with «Tasdiqlash / Rad etish» in its row. */
  decide?: boolean;
  /** A button beside the heading («Taʼtil qoʻshish»). */
  extraAction?: ReactNode;
  subtitle?: ReactNode;
  /** «Kalendar» opens on the calendar. */
  defaultView?: View;
}

export function RequestsCard({ title, csvName, scope, withCalendar = false, decide = false, extraAction, subtitle, defaultView = "list" }: RequestsCardProps) {
  const t = useT();
  const [view, setView] = useState<View>(defaultView);
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState<RequestFilterValue>({ range: DEFAULT_RANGE, typeId: "", status: "" });
  const [month, setMonth] = useState(DEFAULT_MONTH);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [detail, setDetail] = useState<TimeOffRequest | null>(null);
  const [bulk, setBulk] = useState<RequestStatus | null>(null);

  const typesQuery = useLeaveTypes();
  const types = useMemo(() => typeMap(typesQuery.data), [typesQuery.data]);

  const listQuery = useRequests({ scope, search, range: filters.range, typeId: filters.typeId, status: filters.status });
  const calendarQuery = useRequests({ scope, search, range: monthRange(month) });
  const bulkStatus = useSetRequestsStatus();
  const oneStatus = useSetRequestStatus();

  const rows = useMemo(() => {
    const all = listQuery.data ?? [];
    return decide ? [...all.filter((r) => r.status === "PENDING"), ...all.filter((r) => r.status !== "PENDING")] : all;
  }, [listQuery.data, decide]);
  const pendingSelected = rows.filter((row) => selectedIds.includes(row.id) && row.status === "PENDING");

  const columns = useMemo<DataTableColumn<TimeOffRequest>[]>(
    () => [
      {
        id: "employee",
        header: t("common.label.employee"),
        accessor: (row) => employeeOr(row.employeeId, row.employeeName)?.name ?? "",
        minWidth: 220,
        cell: (row) => {
          const person = employeeOr(row.employeeId, row.employeeName);
          return person ? (
            <PersonCell name={person.name} secondary={person.email} avatar={<Avatar name={person.name} tint={person.avatarTint} size="xs" />} />
          ) : (
            "-"
          );
        },
      },
      { id: "from", header: t("common.label.from"), accessor: "from", cell: (row) => formatDate(row.from) },
      { id: "to", header: t("common.label.to"), accessor: "to", cell: (row) => formatDate(row.to) },
      { id: "total", header: t("common.label.total"), accessor: "totalDays", cell: (row) => daysLabel(row.totalDays) },
      { id: "type", header: t("common.label.type"), accessor: (row) => types.get(row.typeId)?.name ?? "", cell: (row) => types.get(row.typeId)?.name ?? "-" },
      { id: "attachment", header: t("time-off.label.attachment"), accessor: (row) => row.attachmentName ?? "", minWidth: 150, cell: (row) => <AttachmentCell name={row.attachmentName} /> },
      { id: "status", header: t("common.label.status"), cell: (row) => <RequestStatusBadge status={row.status} /> },
      ...(decide
        ? [
            {
              id: "decide",
              header: t("common.label.action"),
              align: "right" as const,
              width: 120,
              cell: (row: TimeOffRequest) =>
                row.status === "PENDING" && !fromOdooLive(row) ? (
                  <span className="flex justify-end gap-2" onClick={(event) => event.stopPropagation()}>
                    <IconButton tone="delete" aria-label={t("time-off.list.rejectRow", { name: employeeOr(row.employeeId, row.employeeName)?.name ?? "" })} onClick={() => setDetail(row)}>
                      <X />
                    </IconButton>
                    <IconButton
                      tone="view"
                      aria-label={t("time-off.list.approveRow", { name: employeeOr(row.employeeId, row.employeeName)?.name ?? "" })}
                      disabled={oneStatus.isPending}
                      onClick={() =>
                        oneStatus.mutate(
                          { id: row.id, status: "APPROVED" },
                          { onSuccess: () => toast.success(t("time-off.toast.requestApproved")), onError: () => toast.error(t("time-off.toast.actionFailed")) },
                        )
                      }
                    >
                      <Check />
                    </IconButton>
                  </span>
                ) : null,
            },
          ]
        : []),
    ],
    [types, t, decide, oneStatus],
  );

  const exportCsv = () => {
    if (rows.length === 0) {
      toast.info(t("time-off.toast.nothingToExport"));
      return;
    }
    downloadCsv(
      csvName,
      [
        t("time-off.csv.employee"),
        t("time-off.csv.email"),
        t("time-off.csv.from"),
        t("time-off.csv.to"),
        t("time-off.csv.totalDays"),
        t("time-off.csv.type"),
        t("time-off.csv.attachment"),
        t("time-off.csv.status"),
      ],
      rows.map((row) => {
        const person = employeeOr(row.employeeId, row.employeeName);
        return [person?.name, person?.email, formatDate(row.from), formatDate(row.to), row.totalDays, types.get(row.typeId)?.name, row.attachmentName ?? "", statusLabel(row.status)];
      }),
    );
    toast.success(t("time-off.toast.exported", { count: rows.length }));
  };

  const runBulk = () => {
    if (!bulk) return;
    const count = pendingSelected.length;
    bulkStatus.mutate(
      { ids: pendingSelected.map((row) => row.id), status: bulk },
      {
        onSuccess: () => {
          toast.success(bulk === "APPROVED" ? t("time-off.toast.bulkApproved", { count }) : t("time-off.toast.bulkRejected", { count }));
          setSelectedIds([]);
          setBulk(null);
        },
        onError: () => toast.error(t("time-off.toast.bulkFailed")),
      },
    );
  };

  const actions: ReactNode = (
    <>
      {extraAction}
      <SearchInput placeholder={t("time-off.list.searchEmployee")} value={search} onValueChange={setSearch} wrapperClassName="w-[320px]" />
      <Button leadingIcon={<FileDown />} onClick={exportCsv}>
        {t("time-off.list.downloadCsv")}
      </Button>
      {withCalendar ? (
        <SegmentedControl
          variant="icon"
          aria-label={t("time-off.list.viewSwitch")}
          value={view}
          onValueChange={setView}
          options={[
            { value: "list", icon: <List />, ariaLabel: t("time-off.list.listView") },
            { value: "calendar", icon: <LayoutGrid />, ariaLabel: t("time-off.list.calendarView") },
          ]}
        />
      ) : null}
    </>
  );

  return (
    <>
      <Card className="flex flex-col gap-6">
        <PageHeader title={title} subtitle={subtitle} actions={actions} />
        {view === "calendar" ? (
          <TeamCalendar month={month} onMonthChange={setMonth} requests={calendarQuery.data} types={types} loading={calendarQuery.isLoading} onRequestClick={setDetail} />
        ) : (
          <>
            <RequestFilters value={filters} onChange={setFilters} types={typesQuery.data} />
            {pendingSelected.length > 0 ? (
              <div className="flex flex-wrap items-center gap-4 rounded-control bg-subtle px-5 py-3">
                <span className="text-sm font-semibold text-ink">{t("time-off.list.bulkSelected", { count: pendingSelected.length })}</span>
                <span className="ml-auto flex gap-3">
                  <Button size="sm" variant="secondary" onClick={() => setBulk("REJECTED")}>
                    {t("common.action.reject")}
                  </Button>
                  <Button size="sm" variant="brand" onClick={() => setBulk("APPROVED")}>
                    {t("common.action.approve")}
                  </Button>
                </span>
              </div>
            ) : null}
            <DataTable
              aria-label={title}
              columns={columns}
              data={rows}
              loading={listQuery.isLoading}
              selectable
              selectedIds={selectedIds}
              onSelectedIdsChange={setSelectedIds}
              onRowClick={setDetail}
              minWidth={960}
              entityLabel={t("common.pagination.entries")}
              empty={<EmptyState title={t("time-off.list.emptyTitle")} description={t("time-off.list.emptyTeamDescription")} />}
            />
          </>
        )}
      </Card>

      <RequestDetailDrawer request={detail} open={detail !== null} onOpenChange={(open) => !open && setDetail(null)} mode="manager" types={types} />

      <ConfirmDialog
        open={bulk !== null}
        onOpenChange={(open) => !open && setBulk(null)}
        title={bulk === "APPROVED" ? t("time-off.bulk.approveTitle") : t("time-off.bulk.rejectTitle")}
        description={
          bulk === "APPROVED"
            ? t("time-off.bulk.approveDescription", { count: pendingSelected.length })
            : t("time-off.bulk.rejectDescription", { count: pendingSelected.length })
        }
        confirmLabel={bulk === "APPROVED" ? t("common.action.approve") : t("common.action.reject")}
        cancelLabel={t("common.action.cancel")}
        tone={bulk === "APPROVED" ? "primary" : "danger"}
        loading={bulkStatus.isPending}
        onConfirm={runBulk}
      />
    </>
  );
}
