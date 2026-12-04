// "Add a fine or bonus": a person, an open month, a catalog type (its amount, which a FIXED type lets you override) or a
// free fine / bonus with your own amount and reason, and the day it happened.
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Modal } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { Select, type SelectOption } from "@/components/ui/select";
import { FormGrid } from "@/components/shared/page";
import { tEnum, useT } from "@/i18n";
import type { AdjustmentInput, AdjustmentKind, AdjustmentType, PeriodV2 } from "../../data/types-v2";
import { useAdjustmentTypes, useCreateAdjustment } from "../../api/queries-v2";
import { localized, monthLabel, parseSom, somUnit, toastError, todayIso } from "../../lib/v2";
import { EmployeeSelect, SomInput } from "./fields";

export interface AdjustmentDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Months still open for changes (DRAFT / CALCULATED). */
  openPeriods: readonly PeriodV2[];
  defaultPeriodId?: number | null;
}

type Choice = `type:${number}` | `free:${AdjustmentKind}` | "";

export function AdjustmentDialog({ open, onOpenChange, openPeriods, defaultPeriodId }: AdjustmentDialogProps) {
  const t = useT();
  const create = useCreateAdjustment();
  const types = useAdjustmentTypes();
  const activeTypes = useMemo(() => (types.data ?? []).filter((type) => type.active), [types.data]);

  const [employeeId, setEmployeeId] = useState<number | null>(null);
  const [periodId, setPeriodId] = useState("");
  const [choice, setChoice] = useState<Choice>("");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [occurredOn, setOccurredOn] = useState<string | null>(todayIso());
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => {
    if (!open) return;
    setEmployeeId(null);
    const preferred = openPeriods.find((period) => period.id === defaultPeriodId) ?? openPeriods[0];
    setPeriodId(preferred ? String(preferred.id) : "");
    setChoice("");
    setAmount("");
    setReason("");
    setOccurredOn(todayIso());
    setSubmitted(false);
    // Reset only when the dialog opens.
  }, [open]);

  const selectedType: AdjustmentType | null = choice.startsWith("type:") ? (activeTypes.find((type) => `type:${type.id}` === choice) ?? null) : null;
  const freeKind: AdjustmentKind | null = choice === "free:FINE" ? "FINE" : choice === "free:BONUS" ? "BONUS" : null;
  const showAmount = freeKind !== null || selectedType?.method === "FIXED";
  const amountRequired = freeKind !== null;
  const reasonRequired = freeKind !== null;

  const choiceOptions = useMemo<SelectOption<Choice>[]>(
    () => [
      { value: "free:FINE", label: t("payrollV2.adjustments.dialog.freeFine"), description: t("payrollV2.adjustments.dialog.freeHint") },
      { value: "free:BONUS", label: t("payrollV2.adjustments.dialog.freeBonus"), description: t("payrollV2.adjustments.dialog.freeHint") },
      ...activeTypes.map((type) => ({
        value: `type:${type.id}` as Choice,
        label: `${tEnum("payrollV2.kind", type.kind)}: ${localized(type.labelUz, type.labelRu)}`,
        textValue: `${tEnum("payrollV2.kind", type.kind)}: ${localized(type.labelUz, type.labelRu)}`,
        description: type.method === "FIXED" ? somUnit(type.amount) : t("payrollV2.adjustments.dialog.percentOfBase", { percent: type.percent }),
      })),
    ],
    [activeTypes, t],
  );

  const periodOptions = openPeriods.map((period) => ({
    value: String(period.id),
    label: monthLabel(period.periodStart),
    description: tEnum("payrollV2.periodStatus", period.status),
  }));

  const minor = amount.trim() ? parseSom(amount) : null;
  const errors = {
    employee: submitted && employeeId === null ? t("payrollV2.validation.required") : undefined,
    period: submitted && !periodId ? t("payrollV2.validation.required") : undefined,
    choice: submitted && !choice ? t("payrollV2.validation.required") : undefined,
    amount: !submitted || !showAmount
      ? undefined
      : amountRequired && !amount.trim()
        ? t("payrollV2.validation.required")
        : amount.trim() && (minor === null || minor <= 0)
          ? t("payrollV2.validation.somPositive")
          : undefined,
    reason: submitted && reasonRequired && !reason.trim() ? t("payrollV2.validation.required") : undefined,
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (employeeId === null || !periodId || !choice) return;
    if (showAmount && amountRequired && (minor === null || minor <= 0)) return;
    if (showAmount && amount.trim() && (minor === null || minor <= 0)) return;
    if (reasonRequired && !reason.trim()) return;

    const input: AdjustmentInput = { employeeId, periodId: Number(periodId) };
    if (selectedType) input.typeId = selectedType.id;
    if (freeKind) input.kind = freeKind;
    if (showAmount && minor !== null) input.amount = minor;
    if (reason.trim()) input.reason = reason.trim();
    if (occurredOn) input.occurredOn = occurredOn;

    create.mutate(input, {
      onSuccess: (created) => {
        toast.success(t("payrollV2.adjustments.toast.created", { name: created.employeeName }));
        onOpenChange(false);
      },
      onError: (error) => toastError(error),
    });
  };

  return (
    <Modal
      open={open}
      onOpenChange={(next) => !create.isPending && onOpenChange(next)}
      size="lg"
      title={t("payrollV2.adjustments.dialog.title")}
      description={t("payrollV2.adjustments.dialog.description")}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={create.isPending}>
            {t("payrollV2.action.cancel")}
          </Button>
          <Button type="submit" loading={create.isPending} disabled={openPeriods.length === 0}>
            {t("payrollV2.action.add")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-6">
        {openPeriods.length === 0 ? <Alert tone="warn">{t("payrollV2.adjustments.dialog.noOpenPeriod")}</Alert> : null}
        <FormGrid columns={2}>
          <Field label={t("payrollV2.field.employee")} required error={errors.employee} className="col-span-full">
            <EmployeeSelect value={employeeId} onChange={setEmployeeId} />
          </Field>
          <Field label={t("payrollV2.field.period")} required error={errors.period} hint={t("payrollV2.adjustments.dialog.periodHint")}>
            <Select options={periodOptions} value={periodId} onValueChange={setPeriodId} placeholder={t("payrollV2.field.choose")} disabled={openPeriods.length === 0} />
          </Field>
          <Field label={t("payrollV2.adjustments.dialog.occurredOn")}>
            <DatePicker value={occurredOn} onChange={setOccurredOn} />
          </Field>
          <Field
            label={t("payrollV2.adjustments.dialog.type")}
            required
            error={errors.choice}
            className="col-span-full"
            hint={types.isError ? t("payrollV2.adjustments.dialog.typesError") : undefined}
          >
            <Select<Choice> options={choiceOptions} value={choice} onValueChange={setChoice} placeholder={t("payrollV2.field.choose")} />
          </Field>
          {selectedType?.method === "PERCENT" ? (
            <Alert tone="info" className="col-span-full">
              {t("payrollV2.adjustments.dialog.percentNote", { percent: selectedType.percent })}
            </Alert>
          ) : null}
          {showAmount ? (
            <Field
              label={t("payrollV2.field.amount")}
              required={amountRequired}
              error={errors.amount}
              hint={selectedType ? t("payrollV2.adjustments.dialog.overrideHint", { amount: somUnit(selectedType.amount) }) : undefined}
              className="col-span-full"
            >
              <SomInput value={amount} onChange={(event) => setAmount(event.target.value)} placeholder={selectedType ? String(Math.round(selectedType.amount / 100)) : "0"} />
            </Field>
          ) : null}
          <Field label={t("payrollV2.field.reason")} required={reasonRequired} error={errors.reason} className="col-span-full">
            <Textarea rows={3} value={reason} onChange={(event) => setReason(event.target.value)} placeholder={t("payrollV2.adjustments.dialog.reasonPlaceholder")} />
          </Field>
        </FormGrid>
      </div>
    </Modal>
  );
}
