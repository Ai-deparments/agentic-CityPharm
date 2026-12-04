// The buttons that move a payroll month along: DRAFT → calculate; CALCULATED → recalculate or close (freeze, confirmed);
// FROZEN → mark paid (confirmed). A stale period (changed after its calculation) is recalculated first: its freeze button
// waits, and the recalculation is the main button. An open period (DRAFT / CALCULATED) opened by mistake can be deleted
// (confirmed; the server journals it and refuses while it holds money typed by hand). Clicks never reach the row underneath.
import { useState } from "react";
import { Calculator, CircleCheck, Lock, RefreshCw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import type { PeriodAction, PeriodV2 } from "../../data/types-v2";
import { useDeletePeriod, usePeriodAction } from "../../api/queries-v2";
import { monthLabel, toastError } from "../../lib/v2";

export interface PeriodActionsProps {
  period: PeriodV2;
  size?: "sm" | "md";
  className?: string;
  /** After the period was deleted (the summary page leaves for the list). */
  onDeleted?: () => void;
}

export function PeriodActions({ period, size = "sm", className, onDeleted }: PeriodActionsProps) {
  const t = useT();
  const mutation = usePeriodAction();
  const removal = useDeletePeriod();
  const [confirm, setConfirm] = useState<"freeze" | "mark-paid" | "delete" | null>(null);
  const month = monthLabel(period.periodStart);
  const busy = (action: PeriodAction) => mutation.isPending && mutation.variables?.id === period.id && mutation.variables.action === action;

  const run = (action: PeriodAction) =>
    mutation.mutate(
      { id: period.id, action },
      {
        onSuccess: () => {
          if (action === "calculate") toast.success(t("payrollV2.periods.toast.calculated", { month }));
          if (action === "freeze") toast.success(t("payrollV2.periods.toast.frozen", { month }));
          if (action === "mark-paid") toast.success(t("payrollV2.periods.toast.paid", { month }));
          setConfirm(null);
        },
        onError: (error) => {
          toastError(error);
          setConfirm(null);
        },
      },
    );

  const remove = () =>
    removal.mutate(period.id, {
      onSuccess: () => {
        toast.success(t("payrollV2.periods.toast.deleted", { month }));
        setConfirm(null);
        onDeleted?.();
      },
      onError: (error) => {
        toastError(error);
        setConfirm(null);
      },
    });

  if (period.status === "PAID") return null;
  const open = period.status === "DRAFT" || period.status === "CALCULATED";

  return (
    <div className={cn("flex flex-wrap items-center justify-end gap-2", className)} onClick={(event) => event.stopPropagation()}>
      {period.status === "DRAFT" ? (
        <Button size={size} leadingIcon={<Calculator />} loading={busy("calculate")} disabled={mutation.isPending} onClick={() => run("calculate")}>
          {t("payrollV2.periods.action.calculate")}
        </Button>
      ) : null}
      {period.status === "CALCULATED" ? (
        <>
          <Button
            size={size}
            variant={period.stale ? "primary" : "outline"}
            leadingIcon={<RefreshCw />}
            loading={busy("calculate")}
            disabled={mutation.isPending}
            onClick={() => run("calculate")}
          >
            {t("payrollV2.periods.action.recalculate")}
          </Button>
          <Button
            size={size}
            variant={period.stale ? "outline" : "primary"}
            leadingIcon={<Lock />}
            disabled={mutation.isPending || period.stale}
            title={period.stale ? t("payrollV2.periods.freezeStale") : undefined}
            onClick={() => setConfirm("freeze")}
          >
            {t("payrollV2.periods.action.freeze")}
          </Button>
        </>
      ) : null}
      {period.status === "FROZEN" ? (
        <Button size={size} variant="brand" leadingIcon={<CircleCheck />} disabled={mutation.isPending} onClick={() => setConfirm("mark-paid")}>
          {t("payrollV2.periods.action.markPaid")}
        </Button>
      ) : null}
      {open ? (
        <Button
          size={size}
          variant="ghost"
          leadingIcon={<Trash2 />}
          disabled={mutation.isPending || removal.isPending}
          aria-label={t("payrollV2.periods.action.delete")}
          onClick={() => setConfirm("delete")}
        >
          {t("payrollV2.periods.action.delete")}
        </Button>
      ) : null}

      <ConfirmDialog
        open={confirm === "freeze"}
        onOpenChange={(open) => !open && setConfirm(null)}
        tone="primary"
        title={t("payrollV2.periods.freeze.title", { month })}
        description={t("payrollV2.periods.freeze.description")}
        confirmLabel={t("payrollV2.periods.action.freeze")}
        cancelLabel={t("payrollV2.action.cancel")}
        loading={busy("freeze")}
        onConfirm={() => run("freeze")}
      />
      <ConfirmDialog
        open={confirm === "mark-paid"}
        onOpenChange={(open) => !open && setConfirm(null)}
        tone="primary"
        title={t("payrollV2.periods.markPaid.title", { month })}
        description={t("payrollV2.periods.markPaid.description")}
        confirmLabel={t("payrollV2.periods.action.markPaid")}
        cancelLabel={t("payrollV2.action.cancel")}
        loading={busy("mark-paid")}
        onConfirm={() => run("mark-paid")}
      />
      <ConfirmDialog
        open={confirm === "delete"}
        onOpenChange={(next) => !next && setConfirm(null)}
        tone="danger"
        title={t("payrollV2.periods.delete.title", { month })}
        description={t("payrollV2.periods.delete.description")}
        confirmLabel={t("payrollV2.periods.action.delete")}
        cancelLabel={t("payrollV2.action.cancel")}
        loading={removal.isPending}
        onConfirm={remove}
      />
    </div>
  );
}
