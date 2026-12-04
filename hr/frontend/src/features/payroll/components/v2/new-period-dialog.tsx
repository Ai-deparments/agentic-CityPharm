// "New period": a month (its first day is the period start) and an optional pay date.
import { useEffect, useState, type FormEvent } from "react";
import { addMonths, format, parseISO } from "date-fns";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Modal } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { FormGrid } from "@/components/shared/page";
import { useT } from "@/i18n";
import type { PeriodV2 } from "../../data/types-v2";
import { useCreatePeriod } from "../../api/queries-v2";
import { currentMonth, monthLabel, toastError } from "../../lib/v2";
import { MonthSelect } from "./fields";

export interface NewPeriodDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  existing: readonly PeriodV2[];
}

/** The first month without a period, starting from the current one. */
function suggestedMonth(existing: readonly PeriodV2[]): string {
  const taken = new Set(existing.map((period) => period.periodStart.slice(0, 7)));
  let month = currentMonth();
  for (let i = 0; i < 24 && taken.has(month); i += 1) month = format(addMonths(parseISO(`${month}-01`), 1), "yyyy-MM");
  return month;
}

export function NewPeriodDialog({ open, onOpenChange, existing }: NewPeriodDialogProps) {
  const t = useT();
  const create = useCreatePeriod();
  const [month, setMonth] = useState(currentMonth());
  const [payDate, setPayDate] = useState<string | null>(null);
  const taken = existing.some((period) => period.periodStart.slice(0, 7) === month);

  useEffect(() => {
    if (open) {
      setMonth(suggestedMonth(existing));
      setPayDate(null);
    }
    // Only when the dialog opens: the list refreshing behind it must not move the choice.
  }, [open]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (taken) return;
    create.mutate(
      { periodStart: `${month}-01`, ...(payDate ? { payDate } : {}) },
      {
        onSuccess: () => {
          toast.success(t("payrollV2.periods.toast.created", { month: monthLabel(month) }));
          onOpenChange(false);
        },
        onError: (error) => toastError(error),
      },
    );
  };

  return (
    <Modal
      open={open}
      onOpenChange={(next) => !create.isPending && onOpenChange(next)}
      title={t("payrollV2.periods.new.title")}
      description={t("payrollV2.periods.new.description")}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={create.isPending}>
            {t("payrollV2.action.cancel")}
          </Button>
          <Button type="submit" loading={create.isPending} disabled={taken}>
            {t("payrollV2.action.create")}
          </Button>
        </>
      }
    >
      <FormGrid>
        <Field label={t("payrollV2.periods.new.month")} required error={taken ? t("payrollV2.periods.new.taken") : undefined}>
          <MonthSelect value={month} onValueChange={setMonth} back={12} ahead={6} />
        </Field>
        <Field label={t("payrollV2.periods.new.payDate")} hint={t("payrollV2.periods.new.payDateHint")}>
          <DatePicker value={payDate} onChange={setPayDate} min={`${month}-01`} />
        </Field>
      </FormGrid>
    </Modal>
  );
}
