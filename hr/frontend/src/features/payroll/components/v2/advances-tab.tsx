// "Advances and debts" tab: what each person was given or owes, how much is paid back, what is left and the monthly
// installment; a row opens its repayment history. Only open ones can be edited or cancelled.
import { useMemo, useState } from "react";
import { Ban, Pencil, Plus } from "lucide-react";
import { toast } from "sonner";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Select } from "@/components/ui/select";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { FilterBar, FilterItem } from "@/components/shared/filter-bar";
import { PersonCell } from "@/components/shared/person-cell";
import { tEnum, useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import type { AdvanceStatus, AdvanceV2 } from "../../data/types-v2";
import { MiniTable } from "../mini-table";
import { useAdvances, useCancelAdvance } from "../../api/queries-v2";
import { monthLabel, som, somUnit, toastError } from "../../lib/v2";
import { AdvanceDialog } from "./advance-dialog";
import { AdvanceKindBadge, AdvanceStatusBadge, PeriodStatusBadge } from "./badges";
import { ExpandableTable, type ExpandableColumn } from "./expandable-table";

const STATUSES: AdvanceStatus[] = ["OPEN", "CLOSED", "CANCELLED"];

function Repayments({ row }: { row: AdvanceV2 }) {
  const t = useT();
  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs font-semibold text-ink">{t("payrollV2.advances.history.title")}</p>
      <MiniTable
        rows={row.repayments}
        rowKey={(item, index) => `${item.periodId}-${index}`}
        emptyLabel={t("payrollV2.advances.history.empty")}
        columns={[
          { id: "month", header: t("payrollV2.field.period"), cell: (item) => monthLabel(item.periodStart) },
          { id: "status", header: t("payrollV2.periods.column.status"), cell: (item) => <PeriodStatusBadge status={item.periodStatus} /> },
          { id: "amount", header: t("payrollV2.advances.history.amount"), align: "right", cell: (item) => somUnit(item.amount) },
        ]}
      />
    </div>
  );
}

export function AdvancesTab() {
  const t = useT();
  const [status, setStatus] = useState<AdvanceStatus | "">("OPEN");
  const list = useAdvances({ status });
  const cancel = useCancelAdvance();
  const [dialog, setDialog] = useState<{ open: boolean; editing: AdvanceV2 | null }>({ open: false, editing: null });
  const [cancelling, setCancelling] = useState<AdvanceV2 | null>(null);

  const statusOptions = [{ value: "" as const, label: t("payrollV2.filter.allStatuses") }, ...STATUSES.map((value) => ({ value, label: tEnum("payrollV2.advanceStatus", value) }))];

  const confirmCancel = () => {
    if (!cancelling) return;
    cancel.mutate(cancelling.id, {
      onSuccess: () => {
        toast.success(t("payrollV2.advances.toast.cancelled"));
        setCancelling(null);
      },
      onError: (error) => {
        toastError(error);
        setCancelling(null);
      },
    });
  };

  const columns = useMemo<ExpandableColumn<AdvanceV2>[]>(
    () => [
      {
        id: "employee",
        header: t("payrollV2.field.employee"),
        minWidth: 190,
        cell: (row) => <PersonCell name={row.employeeName} secondary={row.employeeNo} avatar={<Avatar name={row.employeeName} size="xs" />} />,
      },
      {
        id: "kind",
        header: t("payrollV2.advances.column.kind"),
        minWidth: 170,
        cell: (row) => (
          <div className="flex flex-col items-start gap-1">
            <AdvanceKindBadge kind={row.kind} />
            {row.label ? (
              <span className="max-w-[200px] truncate text-[11px] text-ink-3" title={row.label}>
                {row.label}
              </span>
            ) : null}
          </div>
        ),
      },
      { id: "principal", header: t("payrollV2.advances.column.principal"), align: "right", minWidth: 110, cell: (row) => som(row.principal) },
      { id: "repaid", header: t("payrollV2.advances.column.repaid"), align: "right", minWidth: 110, cell: (row) => som(row.repaid) },
      { id: "balance", header: t("payrollV2.advances.column.balance"), align: "right", minWidth: 110, cell: (row) => <span className="font-semibold">{som(row.balance)}</span> },
      { id: "installment", header: t("payrollV2.advances.column.installment"), align: "right", minWidth: 110, cell: (row) => som(row.installment) },
      { id: "startMonth", header: t("payrollV2.advances.column.startMonth"), minWidth: 120, cell: (row) => monthLabel(row.startMonth) },
      { id: "issuedOn", header: t("payrollV2.advances.column.issuedOn"), minWidth: 100, cell: (row) => formatDate(row.issuedOn) },
      { id: "status", header: t("payrollV2.advances.column.status"), minWidth: 100, cell: (row) => <AdvanceStatusBadge status={row.status} /> },
      {
        id: "actions",
        header: <span className="sr-only">{t("payrollV2.field.actions")}</span>,
        align: "right",
        width: 96,
        cell: (row) =>
          row.status === "OPEN" ? (
            <span className="flex justify-end gap-2">
              <IconButton tone="edit" aria-label={t("payrollV2.advances.editAria", { name: row.employeeName })} onClick={() => setDialog({ open: true, editing: row })}>
                <Pencil />
              </IconButton>
              <IconButton tone="delete" variant="soft" aria-label={t("payrollV2.advances.cancelAria", { name: row.employeeName })} onClick={() => setCancelling(row)}>
                <Ban />
              </IconButton>
            </span>
          ) : null,
      },
    ],
    [t],
  );

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <FilterBar>
          <FilterItem width={200}>
            <Select size="sm" aria-label={t("payrollV2.filter.status")} options={statusOptions} value={status} onValueChange={setStatus} />
          </FilterItem>
        </FilterBar>
        <Button size="sm" leadingIcon={<Plus />} onClick={() => setDialog({ open: true, editing: null })}>
          {t("payrollV2.advances.add")}
        </Button>
      </div>
      <p className="text-sm font-medium text-ink-2">{t("payrollV2.advances.description")}</p>
      {list.isError ? (
        <EmptyState size="sm" title={t("payrollV2.state.loadError")} action={<Button size="sm" onClick={() => list.refetch()}>{t("payrollV2.action.retry")}</Button>} />
      ) : (
        <ExpandableTable
          aria-label={t("payrollV2.advances.tableAria")}
          columns={columns}
          rows={list.data ?? []}
          rowKey={(row) => String(row.id)}
          loading={list.isPending}
          minWidth={1180}
          renderExpanded={(row) => <Repayments row={row} />}
          expandLabel={(row) => t("payrollV2.advances.showHistory", { name: row.employeeName })}
          empty={<EmptyState size="sm" title={t("payrollV2.advances.emptyTitle")} description={t("payrollV2.advances.emptyDescription")} />}
        />
      )}
      <AdvanceDialog open={dialog.open} editing={dialog.editing} onOpenChange={(open) => setDialog((current) => ({ ...current, open }))} />
      <ConfirmDialog
        open={cancelling !== null}
        onOpenChange={(open) => !open && setCancelling(null)}
        title={t("payrollV2.advances.cancel.title")}
        description={cancelling ? t("payrollV2.advances.cancel.description", { name: cancelling.employeeName, amount: somUnit(cancelling.balance) }) : undefined}
        confirmLabel={t("payrollV2.advances.cancel.confirm")}
        cancelLabel={t("payrollV2.action.back")}
        loading={cancel.isPending}
        onConfirm={confirmCancel}
      />
    </div>
  );
}
