// Manage Employees (frames 19–22): card with header, filter row, table, numbered pagination.
import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { Download, Eye, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { employeeById } from "@/data/people";
import { namesOf, useDirectory } from "@/lib/directory";
import { t, tEnum, useT } from "@/i18n";
import { Avatar, Button, Card, IconButton, SearchInput, Select, toOptions } from "@/components/ui";
import { ConfirmDialog, DataTable, EmptyState, FilterBar, FilterItem, fromOdooLive, Page, PageHeader, PersonCell, SourceBadge, type DataTableColumn } from "@/components/shared";
import { useDeleteEmployee, useEmployees } from "../api/hooks";
import { handleOf } from "../data/handle";
import { EMPTY_FILTERS, SOURCE_OPTIONS, STATUS_OPTIONS, type EmployeeFilters, type EmployeeRecord, type EmployeeSource, type EmployeeStatus } from "../data/types";
import { OdooSyncBar } from "../components/OdooSyncBar";
import { EmployeeFormDrawer } from "../components/EmployeeFormDrawer";
import { StatusMenu } from "../components/StatusMenu";

const managerHandle = (employee: EmployeeRecord) => {
  const manager = employeeById(employee.managerId);
  return manager ? handleOf(manager.name) : "-";
};

const sourceLabel = (e: EmployeeRecord) =>
  e.source === "odoo" ? (e.odooArchived ? t("common.source.odooArchived") : t("common.source.odoo")) : t("common.source.manual");

function downloadCsv(rows: readonly EmployeeRecord[]) {
  const header = [
    t("employees.table.employeeNo"),
    t("employees.table.name"),
    t("common.label.email"),
    t("common.label.jobTitle"),
    t("common.label.lineManager"),
    t("common.label.department"),
    t("common.label.office"),
    t("common.label.status"),
    t("employees.table.account"),
    t("common.source.all"),
  ];
  const escape = (value: string) => `"${value.replace(/"/g, '""')}"`;
  const lines = rows.map((e) =>
    [e.employeeNo, e.name, e.email, e.jobTitle, managerHandle(e), e.department, e.office, tEnum("common.employeeStatus", e.status), tEnum("common.accountStatus", e.accountStatus), sourceLabel(e)].map(escape).join(","),
  );
  const blob = new Blob([[header.join(","), ...lines].join("\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = t("employees.manage.csvFileName");
  link.click();
  URL.revokeObjectURL(url);
}

export function ManageEmployeesPage() {
  const directory = useDirectory();
  const JOB_TITLES = namesOf(directory.jobTitles);
  const OFFICES = namesOf(directory.offices);
  const t = useT();
  const navigate = useNavigate();
  const [filters, setFilters] = useState<EmployeeFilters>(EMPTY_FILTERS);
  const [drawer, setDrawer] = useState<{ open: boolean; employee: EmployeeRecord | null }>({ open: false, employee: null });
  const [deleting, setDeleting] = useState<EmployeeRecord | null>(null);
  const [selected, setSelected] = useState<string[]>([]);

  const { data: rows = [], isLoading, isError, refetch } = useEmployees(filters);
  const remove = useDeleteEmployee();
  const filtered = filters !== EMPTY_FILTERS && Object.values(filters).some(Boolean);
  const patch = (change: Partial<EmployeeFilters>) => setFilters((current) => ({ ...current, ...change }));

  const columns = useMemo<DataTableColumn<EmployeeRecord>[]>(
    () => [
      {
        id: "name",
        header: t("employees.table.employeeName"),
        accessor: "name",
        minWidth: 180,
        cell: (e) => <PersonCell name={e.name} secondary={e.email} avatar={<Avatar name={e.name} tint={e.avatarTint} size="xs" />} />,
      },
      { id: "source", header: t("employees.table.source"), accessor: (e) => sourceLabel(e), cell: (e) => <SourceBadge mark={e} />, minWidth: 140, className: "whitespace-nowrap" },
      { id: "jobTitle", header: t("common.label.jobTitle"), accessor: (e) => e.jobTitle || null, minWidth: 125, className: "whitespace-nowrap" },
      { id: "manager", header: t("common.label.lineManager"), accessor: (e) => employeeById(e.managerId)?.name ?? null, cell: (e) => managerHandle(e), minWidth: 135, className: "whitespace-nowrap" },
      { id: "department", header: t("common.label.department"), accessor: "department", minWidth: 132, className: "whitespace-nowrap" },
      { id: "office", header: t("common.label.office"), accessor: "office", minWidth: 130, className: "whitespace-nowrap" },
      {
        id: "status",
        header: t("employees.table.employeeStatus"),
        accessor: "status",
        sortable: false,
        minWidth: 150,
        cell: (e) => (
          // Menu items render through a portal but React events still bubble to the row: keep the row click out.
          <span className="inline-flex" onClick={(event) => event.stopPropagation()}>
            <StatusMenu employeeId={e.id} employeeName={e.name} status={e.status} />
          </span>
        ),
      },
      { id: "account", header: t("employees.table.account"), accessor: (e) => tEnum("common.accountStatus", e.accountStatus), minWidth: 121, className: "whitespace-nowrap" },
      {
        id: "actions",
        header: "",
        align: "right",
        width: 140,
        cell: (e) => (
          <span className="flex justify-end gap-2" onClick={(event) => event.stopPropagation()}>
            <IconButton tone="view" aria-label={t("employees.row.view", { name: e.name })} onClick={() => navigate(e.id)}>
              <Eye />
            </IconButton>
            <IconButton tone="edit" aria-label={t("employees.row.edit", { name: e.name })} onClick={() => setDrawer({ open: true, employee: e })}>
              <Pencil />
            </IconButton>
            <IconButton
              tone="delete"
              aria-label={fromOdooLive(e) ? t("common.source.deleteInOdoo") : t("employees.row.delete", { name: e.name })}
              title={fromOdooLive(e) ? t("common.source.deleteInOdoo") : undefined}
              disabled={fromOdooLive(e)}
              onClick={() => setDeleting(e)}
            >
              <Trash2 />
            </IconButton>
          </span>
        ),
      },
    ],
    [navigate, t],
  );

  const showEmpty = !isLoading && !isError && rows.length === 0 && !filtered;

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <PageHeader
          title={t("employees.manage.title")}
          subtitle={t("employees.manage.subtitle")}
          actions={
            <>
              <Button
                variant="secondary"
                leadingIcon={<Download />}
                disabled={rows.length === 0}
                onClick={() => {
                  downloadCsv(rows);
                  toast.success(t("employees.toast.downloaded", { count: rows.length }));
                }}
              >
                {t("common.action.download")}
              </Button>
              <Button leadingIcon={<Plus />} onClick={() => setDrawer({ open: true, employee: null })}>
                {t("common.action.addNew")}
              </Button>
            </>
          }
        />
        <OdooSyncBar />
        <FilterBar>
          <FilterItem grow>
            <SearchInput placeholder={t("employees.manage.searchPlaceholder")} value={filters.query} onValueChange={(query) => patch({ query })} />
          </FilterItem>
          <FilterItem width={176}>
            <Select aria-label={t("common.label.office")} options={toOptions(OFFICES, t("common.label.allOffices"))} value={filters.office} onValueChange={(office) => patch({ office })} />
          </FilterItem>
          <FilterItem width={196}>
            <Select aria-label={t("common.label.jobTitle")} options={toOptions(JOB_TITLES, t("common.label.allJobTitles"))} value={filters.jobTitle} onValueChange={(jobTitle) => patch({ jobTitle })} />
          </FilterItem>
          <FilterItem width={180}>
            <Select<EmployeeStatus | ""> aria-label={t("common.label.status")} options={STATUS_OPTIONS} value={filters.status} onValueChange={(status) => patch({ status })} />
          </FilterItem>
          <FilterItem width={196}>
            <Select<EmployeeSource> aria-label={t("employees.table.source")} options={SOURCE_OPTIONS} value={filters.source} onValueChange={(source) => patch({ source })} />
          </FilterItem>
        </FilterBar>

        {isError ? (
          <EmptyState title={t("employees.error.listTitle")} description={t("employees.error.listDescription")} action={<Button onClick={() => refetch()}>{t("common.action.tryAgain")}</Button>} />
        ) : showEmpty ? (
          <EmptyState
            title={t("employees.empty.title")}
            description={t("employees.empty.description")}
            action={
              <Button leadingIcon={<Plus />} onClick={() => setDrawer({ open: true, employee: null })}>
                {t("common.action.addNew")}
              </Button>
            }
          />
        ) : (
          <DataTable
            aria-label={t("employees.manage.tableAria")}
            columns={columns}
            data={rows}
            loading={isLoading}
            selectable
            selectedIds={selected}
            onSelectedIdsChange={setSelected}
            footer="pages"
            entityLabel={t("employees.manage.entity")}
            minWidth={1297}
            onRowClick={(e) => navigate(e.id)}
            empty={<EmptyState size="sm" title={t("employees.empty.noResultsTitle")} description={t("employees.empty.noResultsDescription")} />}
          />
        )}
      </Card>

      <EmployeeFormDrawer open={drawer.open} employee={drawer.employee} onOpenChange={(open) => setDrawer((d) => ({ ...d, open }))} />

      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("employees.confirm.deleteTitle")}
        description={deleting ? t("employees.confirm.deleteDescription", { name: deleting.name }) : undefined}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={() => {
          if (!deleting) return;
          const name = deleting.name;
          remove.mutate(deleting.id, {
            onSuccess: () => {
              setDeleting(null);
              setSelected((ids) => ids.filter((id) => id !== deleting.id));
              toast.success(t("employees.toast.deleted", { name }));
            },
            onError: () => toast.error(t("employees.toast.deleteError")),
          });
        }}
      />
    </Page>
  );
}
