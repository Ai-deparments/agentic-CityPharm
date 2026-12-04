// "Events" tab: every fine, bonus and correction, filtered by open month and kind. Automatic lateness fines open the
// late days they were counted from. Rows of a closed month have no actions.
import { useMemo, useState } from "react";
import { Ban, Plus } from "lucide-react";
import { toast } from "sonner";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Select } from "@/components/ui/select";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { FilterBar, FilterItem } from "@/components/shared/filter-bar";
import { PersonCell } from "@/components/shared/person-cell";
import { tEnum, useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatDate, formatInteger } from "@/lib/format";
import type { AdjustmentV2 } from "../../data/types-v2";
import { useAdjustments, useCancelAdjustment, usePeriodsV2 } from "../../api/queries-v2";
import { dateTimeLabel, monthLabel, som, somSigned, toastError } from "../../lib/v2";
import { AdjustmentDialog } from "./adjustment-dialog";
import { AdjustmentKindBadge, AdjustmentStatusBadge } from "./badges";
import { ExpandableTable, type ExpandableColumn } from "./expandable-table";

const KINDS = ["FINE", "BONUS", "CORRECTION"] as const;

function LatenessDays({ row }: { row: AdjustmentV2 }) {
  const t = useT();
  const days = row.detail.days ?? [];
  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs font-semibold text-ink">
        {t("payrollV2.adjustments.late.title", { count: days.length })}
        {row.detail.units !== undefined && row.detail.unit ? (
          <span className="ml-2 font-medium text-ink-3">
            {t("payrollV2.adjustments.late.units", { units: formatInteger(row.detail.units), unit: tEnum("payrollV2.latenessUnit", row.detail.unit) })}
          </span>
        ) : null}
      </p>
      <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
        {days.map((day) => (
          <li key={day.date} className="rounded-sm border border-line bg-surface px-3 py-2">
            <p className="text-xs font-semibold text-ink">{formatDate(day.date)}</p>
            <p className="text-[11px] font-medium text-ink-3">{t("payrollV2.adjustments.late.minutes", { minutes: formatInteger(day.minutes) })}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function AdjustmentsTab() {
  const t = useT();
  const periods = usePeriodsV2();
  const openPeriods = useMemo(() => (periods.data ?? []).filter((period) => period.status === "DRAFT" || period.status === "CALCULATED"), [periods.data]);
  const [period, setPeriod] = useState("");
  const [kind, setKind] = useState("");
  const [adding, setAdding] = useState(false);
  const [cancelling, setCancelling] = useState<AdjustmentV2 | null>(null);
  const list = useAdjustments({ period: period || undefined, kind: kind || undefined });
  const cancel = useCancelAdjustment();

  const periodOptions = [
    { value: "", label: t("payrollV2.filter.allOpenPeriods") },
    ...openPeriods.map((item) => ({ value: String(item.id), label: monthLabel(item.periodStart), description: tEnum("payrollV2.periodStatus", item.status) })),
  ];
  const kindOptions = [{ value: "", label: t("payrollV2.filter.allKinds") }, ...KINDS.map((value) => ({ value, label: tEnum("payrollV2.kind", value) }))];

  const confirmCancel = () => {
    if (!cancelling) return;
    cancel.mutate(cancelling.id, {
      onSuccess: () => {
        toast.success(t("payrollV2.adjustments.toast.cancelled"));
        setCancelling(null);
      },
      onError: (error) => {
        toastError(error);
        setCancelling(null);
      },
    });
  };

  const columns = useMemo<ExpandableColumn<AdjustmentV2>[]>(
    () => [
      {
        id: "employee",
        header: t("payrollV2.field.employee"),
        minWidth: 190,
        cell: (row) => <PersonCell name={row.employeeName} secondary={row.employeeNo} avatar={<Avatar name={row.employeeName} size="xs" />} />,
      },
      {
        id: "period",
        header: t("payrollV2.field.period"),
        minWidth: 120,
        cell: (row) => (
          <div>
            <p className="font-semibold">{monthLabel(row.periodStart)}</p>
            <p className="text-[11px] text-ink-3">{tEnum("payrollV2.periodStatus", row.periodStatus)}</p>
          </div>
        ),
      },
      {
        id: "kind",
        header: t("payrollV2.adjustments.column.kind"),
        minWidth: 130,
        cell: (row) => (
          <div className="flex flex-wrap items-center gap-1.5">
            <AdjustmentKindBadge kind={row.kind} />
            {row.source === "ATTENDANCE" ? (
              <Badge tone="warn" size="sm">
                {t("payrollV2.adjustments.auto")}
              </Badge>
            ) : null}
          </div>
        ),
      },
      {
        id: "what",
        header: t("payrollV2.adjustments.column.what"),
        minWidth: 200,
        cell: (row) => {
          const title = row.typeLabel || row.reason || "—";
          const secondary = row.kind === "CORRECTION" && row.correctsPeriod ? t("payrollV2.adjustments.correctsPeriod", { month: monthLabel(row.correctsPeriod) }) : row.typeLabel ? row.reason : "";
          return (
            <div className="max-w-[280px]">
              <p className="truncate font-semibold" title={title}>
                {title}
              </p>
              {secondary ? (
                <p className="truncate text-[11px] text-ink-3" title={secondary}>
                  {secondary}
                </p>
              ) : null}
            </div>
          );
        },
      },
      {
        id: "amount",
        header: t("payrollV2.field.amount"),
        align: "right",
        minWidth: 130,
        cell: (row) => (
          <div>
            <p className="font-semibold tabular-nums">{row.method === "PERCENT" ? `${row.percent}%` : som(row.amount)}</p>
            {row.effectiveAmount !== null ? (
              <p className={cn("text-[11px] tabular-nums", row.effectiveAmount < 0 ? "text-danger" : "text-ink-3")}>
                {t("payrollV2.adjustments.effect", { amount: somSigned(row.effectiveAmount) })}
              </p>
            ) : null}
          </div>
        ),
      },
      { id: "occurredOn", header: t("payrollV2.adjustments.column.occurredOn"), minWidth: 100, cell: (row) => formatDate(row.occurredOn) },
      { id: "status", header: t("payrollV2.adjustments.column.status"), minWidth: 100, cell: (row) => <AdjustmentStatusBadge status={row.status} /> },
      {
        id: "created",
        header: t("payrollV2.adjustments.column.created"),
        minWidth: 140,
        cell: (row) => (
          <div>
            <p>{row.createdBy || "—"}</p>
            <p className="text-[11px] text-ink-3">{dateTimeLabel(row.createdAt)}</p>
          </div>
        ),
      },
      {
        id: "actions",
        header: <span className="sr-only">{t("payrollV2.field.actions")}</span>,
        align: "right",
        width: 64,
        cell: (row) =>
          row.editable && row.status === "ACTIVE" ? (
            <IconButton tone="delete" variant="soft" aria-label={t("payrollV2.adjustments.cancelAria", { name: row.employeeName })} onClick={() => setCancelling(row)}>
              <Ban />
            </IconButton>
          ) : null,
      },
    ],
    [t],
  );

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <FilterBar>
          <FilterItem width={220}>
            <Select size="sm" aria-label={t("payrollV2.filter.period")} options={periodOptions} value={period} onValueChange={setPeriod} />
          </FilterItem>
          <FilterItem width={180}>
            <Select size="sm" aria-label={t("payrollV2.filter.kind")} options={kindOptions} value={kind} onValueChange={setKind} />
          </FilterItem>
        </FilterBar>
        <Button size="sm" leadingIcon={<Plus />} onClick={() => setAdding(true)}>
          {t("payrollV2.adjustments.add")}
        </Button>
      </div>

      {list.isError ? (
        <EmptyState size="sm" title={t("payrollV2.state.loadError")} action={<Button size="sm" onClick={() => list.refetch()}>{t("payrollV2.action.retry")}</Button>} />
      ) : (
        <ExpandableTable
          aria-label={t("payrollV2.adjustments.tableAria")}
          columns={columns}
          rows={list.data ?? []}
          rowKey={(row) => String(row.id)}
          loading={list.isPending}
          minWidth={1120}
          canExpand={(row) => row.source === "ATTENDANCE" && (row.detail.days?.length ?? 0) > 0}
          renderExpanded={(row) => <LatenessDays row={row} />}
          expandLabel={(row) => t("payrollV2.adjustments.showDays", { name: row.employeeName })}
          empty={<EmptyState size="sm" title={t("payrollV2.adjustments.emptyTitle")} description={t("payrollV2.adjustments.emptyDescription")} />}
        />
      )}

      <AdjustmentDialog open={adding} onOpenChange={setAdding} openPeriods={openPeriods} defaultPeriodId={period ? Number(period) : null} />
      <ConfirmDialog
        open={cancelling !== null}
        onOpenChange={(open) => !open && setCancelling(null)}
        title={t("payrollV2.adjustments.cancel.title")}
        description={cancelling ? t("payrollV2.adjustments.cancel.description", { name: cancelling.employeeName }) : undefined}
        confirmLabel={t("payrollV2.adjustments.cancel.confirm")}
        cancelLabel={t("payrollV2.action.back")}
        loading={cancel.isPending}
        onConfirm={confirmCancel}
      />
    </div>
  );
}
