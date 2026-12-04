// Correction of a closed month for one person: the closed month never changes; the signed amount goes into the next
// open month as its own line.
import { useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { FormGrid } from "@/components/shared/page";
import { useT } from "@/i18n";
import type { PeriodRecordRow, PeriodV2 } from "../../data/types-v2";
import { useCreateCorrection } from "../../api/queries-v2";
import { monthLabel, parseSom, somUnit, toastError } from "../../lib/v2";
import { GroupField, SomInput } from "./fields";

type Direction = "pay" | "takeBack";

export interface CorrectionDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  period: PeriodV2;
  record: PeriodRecordRow | null;
}

export function CorrectionDialog({ open, onOpenChange, period, record }: CorrectionDialogProps) {
  const t = useT();
  const create = useCreateCorrection();
  const [direction, setDirection] = useState<Direction>("pay");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => {
    if (open) {
      setDirection("pay");
      setAmount("");
      setReason("");
      setSubmitted(false);
    }
  }, [open]);

  const minor = parseSom(amount);
  const amountError = !submitted ? undefined : !amount.trim() ? t("payrollV2.validation.required") : minor === null || minor <= 0 ? t("payrollV2.validation.somPositive") : undefined;
  const reasonError = submitted && !reason.trim() ? t("payrollV2.validation.required") : undefined;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (!record || minor === null || minor <= 0 || !reason.trim()) return;
    create.mutate(
      { employeeId: record.employeeId, correctsPeriodId: period.id, amount: direction === "pay" ? minor : -minor, reason: reason.trim() },
      {
        onSuccess: () => {
          toast.success(t("payrollV2.correction.toast.created", { name: record.name }));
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
      size="lg"
      title={t("payrollV2.correction.title")}
      description={record ? t("payrollV2.correction.subtitle", { name: record.name, month: monthLabel(period.periodStart) }) : undefined}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={create.isPending}>
            {t("payrollV2.action.cancel")}
          </Button>
          <Button type="submit" loading={create.isPending}>
            {t("payrollV2.correction.submit")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-6">
        <Alert tone="info">{t("payrollV2.correction.explain")}</Alert>
        {record ? (
          <p className="text-sm font-medium text-ink-2">
            {t("payrollV2.correction.wasNet", { amount: somUnit(record.net) })}
          </p>
        ) : null}
        <FormGrid>
          <GroupField label={t("payrollV2.correction.direction")}>
            <SegmentedControl<Direction>
              aria-label={t("payrollV2.correction.direction")}
              value={direction}
              onValueChange={setDirection}
              options={[
                { value: "pay", label: t("payrollV2.correction.pay") },
                { value: "takeBack", label: t("payrollV2.correction.takeBack") },
              ]}
            />
          </GroupField>
          <Field label={t("payrollV2.correction.amount")} required error={amountError} hint={t("payrollV2.correction.amountHint")}>
            <SomInput value={amount} onChange={(event) => setAmount(event.target.value)} />
          </Field>
          <Field label={t("payrollV2.correction.reason")} required error={reasonError}>
            <Textarea rows={3} value={reason} onChange={(event) => setReason(event.target.value)} placeholder={t("payrollV2.correction.reasonPlaceholder")} />
          </Field>
        </FormGrid>
      </div>
    </Modal>
  );
}
