import { useMemo, useState } from "react";
import { toast } from "sonner";
import { useT } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { BriefcaseBusiness, Pencil, Plus, Trash2 } from "lucide-react";
import { Button, IconButton, SearchInput, Switch } from "@/components/ui";
import { ConfirmDialog, DataTable, EmptyState, fromOdooLive, SourceBadge, type DataTableColumn } from "@/components/shared";
import { useJobTitleMutations, useJobTitles } from "../api/queries";
import type { JobTitle } from "../data/types";
import { SettingsCard } from "../components/SettingsCard";
import { SettingsErrorState } from "../components/SettingsStates";
import { JobTitleDrawer } from "../components/JobTitleDrawer";

type DrawerState = { mode: "create" } | { mode: "edit"; jobTitle: JobTitle } | null;

/** Frame 111 — Job Titles table with search, Add New, active toggle and edit / delete actions. */
export function JobTitlesPage() {
  const t = useT();
  const [search, setSearch] = useState("");
  const jobTitles = useJobTitles(search);
  const { update, remove } = useJobTitleMutations();
  const [drawer, setDrawer] = useState<DrawerState>(null);
  const [deleting, setDeleting] = useState<JobTitle | null>(null);

  const columns = useMemo<DataTableColumn<JobTitle>[]>(
    () => [
      { id: "title", header: t("common.label.jobTitle"), accessor: "title", sortable: false, minWidth: 260 },
      { id: "source", header: t("employees.table.source"), accessor: (row) => row.source ?? null, sortable: false, width: 180, cell: (row) => <SourceBadge mark={row} /> },
      { id: "employees", header: t("settings.jobTitles.column.employees"), accessor: "employees", width: 240, cell: (row) => formatInteger(row.employees) },
      {
        id: "active",
        header: t("common.status.active"),
        width: 120,
        cell: (row) => (
          <Switch
            aria-label={t("settings.jobTitles.activeAria", { title: row.title })}
            checked={row.active}
            onCheckedChange={(active) =>
              update.mutate({ id: row.id, patch: { active } }, { onSuccess: () => toast.success(t(active ? "settings.jobTitles.toast.activated" : "settings.jobTitles.toast.deactivated", { title: row.title })) })
            }
          />
        ),
      },
      {
        id: "actions",
        header: t("common.label.action"),
        align: "right",
        width: 120,
        cell: (row) => (
          <span className="flex justify-end gap-2">
            <IconButton tone="edit" aria-label={t("settings.jobTitles.editAria", { title: row.title })} onClick={() => setDrawer({ mode: "edit", jobTitle: row })}>
              <Pencil />
            </IconButton>
            <IconButton
              tone="delete"
              aria-label={fromOdooLive(row) ? t("common.source.deleteInOdoo") : t("settings.jobTitles.deleteAria", { title: row.title })}
              disabled={fromOdooLive(row)}
              onClick={() => setDeleting(row)}
            >
              <Trash2 />
            </IconButton>
          </span>
        ),
      },
    ],
    [update, t],
  );

  const confirmDelete = () => {
    if (!deleting) return;
    remove.mutate(deleting.id, {
      onSuccess: () => {
        toast.success(t("settings.jobTitles.toast.deleted", { title: deleting.title }));
        setDeleting(null);
      },
      onError: () => toast.error(t("settings.jobTitles.toast.deleteFailed")),
    });
  };

  return (
    <SettingsCard
      title={t("settings.jobTitles.title")}
      actions={
        <>
          <SearchInput aria-label={t("settings.jobTitles.searchPlaceholder")} placeholder={t("settings.jobTitles.searchPlaceholder")} value={search} onValueChange={setSearch} wrapperClassName="w-[300px]" />
          <Button leadingIcon={<Plus />} onClick={() => setDrawer({ mode: "create" })}>
            {t("common.action.addNew")}
          </Button>
        </>
      }
    >
      {jobTitles.isError ? (
        <SettingsErrorState onRetry={() => jobTitles.refetch()} />
      ) : (
        <DataTable
          aria-label={t("settings.jobTitles.tableAria")}
          columns={columns}
          data={jobTitles.data ?? []}
          loading={jobTitles.isLoading}
          skeletonRows={4}
          footer="pages"
          defaultPageSize={8}
          density="md"
          entityLabel={t("settings.jobTitles.entity")}
          empty={
            <EmptyState
              size="sm"
              illustration={<BriefcaseBusiness className="size-12 text-ink-3" strokeWidth={1.25} />}
              title={search ? t("settings.jobTitles.emptySearchTitle") : t("settings.jobTitles.emptyTitle")}
              description={search ? t("settings.jobTitles.emptySearchDescription") : t("settings.jobTitles.emptyDescription")}
              action={
                search ? (
                  <Button variant="secondary" size="sm" onClick={() => setSearch("")}>
                    {t("settings.jobTitles.clearSearch")}
                  </Button>
                ) : (
                  <Button size="sm" leadingIcon={<Plus />} onClick={() => setDrawer({ mode: "create" })}>
                    {t("common.action.addNew")}
                  </Button>
                )
              }
            />
          }
        />
      )}

      <JobTitleDrawer open={drawer !== null} onOpenChange={(open) => !open && setDrawer(null)} jobTitle={drawer?.mode === "edit" ? drawer.jobTitle : null} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("settings.jobTitles.deleteTitle")}
        description={t("settings.jobTitles.deleteDescription", { title: deleting?.title ?? t("settings.jobTitles.thisJobTitle") })}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={confirmDelete}
      />
    </SettingsCard>
  );
}
