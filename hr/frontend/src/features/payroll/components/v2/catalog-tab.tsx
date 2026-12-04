// "Catalog" tab: the company's list of fine and bonus types. A used type is never deleted by the server; it is switched
// off instead, and the toast says which happened.
import { useMemo, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { EmptyState } from "@/components/shared/empty-state";
import { tEnum, useT } from "@/i18n";
import { formatInteger } from "@/lib/format";
import type { AdjustmentType } from "../../data/types-v2";
import { useAdjustmentTypes, useDeleteAdjustmentType, usePayrollRoles } from "../../api/queries-v2";
import { localized, somUnit, toastError } from "../../lib/v2";
import { AdjustmentKindBadge } from "./badges";
import { AdjustmentTypeDialog } from "./adjustment-type-dialog";

export function CatalogTab() {
  const t = useT();
  const types = useAdjustmentTypes();
  const roles = usePayrollRoles();
  const remove = useDeleteAdjustmentType();
  const [dialog, setDialog] = useState<{ open: boolean; editing: AdjustmentType | null }>({ open: false, editing: null });
  const [deleting, setDeleting] = useState<AdjustmentType | null>(null);
  const roleName = useMemo(() => new Map((roles.data ?? []).map((role) => [role.key, role.name])), [roles.data]);

  const confirmDelete = () => {
    if (!deleting) return;
    remove.mutate(deleting.id, {
      onSuccess: (answer) => {
        toast.success(answer.deactivated ? t("payrollV2.catalog.toast.deactivated") : t("payrollV2.catalog.toast.deleted"));
        setDeleting(null);
      },
      onError: (error) => {
        toastError(error);
        setDeleting(null);
      },
    });
  };

  const columns = useMemo<DataTableColumn<AdjustmentType>[]>(
    () => [
      {
        id: "label",
        header: t("payrollV2.catalog.column.name"),
        accessor: (row) => localized(row.labelUz, row.labelRu),
        minWidth: 200,
        cell: (row) => {
          const main = localized(row.labelUz, row.labelRu);
          const other = main === row.labelUz ? row.labelRu : row.labelUz;
          return (
            <div>
              <p className="text-[13px] font-semibold text-ink">{main}</p>
              {other && other !== main ? <p className="text-[11px] font-medium text-ink-3">{other}</p> : null}
            </div>
          );
        },
      },
      { id: "kind", header: t("payrollV2.catalog.column.kind"), accessor: "kind", minWidth: 100, cell: (row) => <AdjustmentKindBadge kind={row.kind} /> },
      {
        id: "value",
        header: t("payrollV2.catalog.column.value"),
        accessor: (row) => (row.method === "FIXED" ? row.amount : Number(row.percent)),
        align: "right",
        minWidth: 140,
        cell: (row) => (
          <div>
            <p className="font-semibold tabular-nums">{row.method === "FIXED" ? somUnit(row.amount) : `${row.percent}%`}</p>
            <p className="text-[11px] text-ink-3">{tEnum("payrollV2.method", row.method)}</p>
          </div>
        ),
      },
      {
        id: "roles",
        header: t("payrollV2.catalog.column.roles"),
        minWidth: 180,
        cell: (row) =>
          row.allowedRoles.length === 0 ? (
            <span className="text-ink-3">{t("payrollV2.catalog.anyEditor")}</span>
          ) : (
            <span className="flex flex-wrap gap-1">
              {row.allowedRoles.map((key) => (
                <Badge key={key} tone="neutral" caps={false} size="sm">
                  {roleName.get(key) ?? key}
                </Badge>
              ))}
            </span>
          ),
      },
      {
        id: "active",
        header: t("payrollV2.catalog.column.active"),
        accessor: "active",
        minWidth: 100,
        cell: (row) => <Badge tone={row.active ? "success" : "neutral"}>{row.active ? t("payrollV2.catalog.active") : t("payrollV2.catalog.inactive")}</Badge>,
      },
      { id: "used", header: t("payrollV2.catalog.column.used"), accessor: "usedCount", align: "right", minWidth: 90, cell: (row) => formatInteger(row.usedCount) },
      {
        id: "actions",
        header: <span className="sr-only">{t("payrollV2.field.actions")}</span>,
        align: "right",
        width: 96,
        cell: (row) => {
          const name = localized(row.labelUz, row.labelRu);
          return (
            <span className="flex justify-end gap-2">
              <IconButton tone="edit" aria-label={t("payrollV2.catalog.editAria", { name })} onClick={() => setDialog({ open: true, editing: row })}>
                <Pencil />
              </IconButton>
              <IconButton tone="delete" aria-label={t("payrollV2.catalog.deleteAria", { name })} onClick={() => setDeleting(row)}>
                <Trash2 />
              </IconButton>
            </span>
          );
        },
      },
    ],
    [t, roleName],
  );

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className="max-w-[640px] text-sm font-medium text-ink-2">{t("payrollV2.catalog.description")}</p>
        <Button size="sm" leadingIcon={<Plus />} onClick={() => setDialog({ open: true, editing: null })}>
          {t("payrollV2.catalog.add")}
        </Button>
      </div>
      {types.isError ? (
        <EmptyState size="sm" title={t("payrollV2.state.loadError")} action={<Button size="sm" onClick={() => types.refetch()}>{t("payrollV2.action.retry")}</Button>} />
      ) : (
        <DataTable
          aria-label={t("payrollV2.catalog.tableAria")}
          columns={columns}
          data={types.data ?? []}
          loading={types.isPending}
          footer="none"
          density="sm"
          minWidth={900}
          empty={<EmptyState size="sm" title={t("payrollV2.catalog.emptyTitle")} description={t("payrollV2.catalog.emptyDescription")} />}
        />
      )}
      <AdjustmentTypeDialog open={dialog.open} editing={dialog.editing} onOpenChange={(open) => setDialog((current) => ({ ...current, open }))} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("payrollV2.catalog.delete.title")}
        description={deleting ? t("payrollV2.catalog.delete.description", { name: localized(deleting.labelUz, deleting.labelRu) }) : undefined}
        confirmLabel={t("payrollV2.action.delete")}
        cancelLabel={t("payrollV2.action.cancel")}
        loading={remove.isPending}
        onConfirm={confirmDelete}
      />
    </div>
  );
}
