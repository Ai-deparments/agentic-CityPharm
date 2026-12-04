// Add an advance or a debt (who, how much, how much per month, from which month), or edit an open one's label,
// monthly installment and first month.
import { useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Modal } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { FormGrid } from "@/components/shared/page";
import { tEnum, useT } from "@/i18n";
import type { AdvanceKind, AdvanceV2 } from "../../data/types-v2";
import { useCreateAdvance, useUpdateAdvance } from "../../api/queries-v2";
import { currentMonth, parseSom, somInput, somUnit, toastError, todayIso } from "../../lib/v2";
import { EmployeeSelect, GroupField, MonthSelect, SomInput } from "./fields";

export interface AdvanceDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** null = a new advance or debt. */
  editing: AdvanceV2 | null;
}

export function AdvanceDialog({ open, onOpenChange, editing }: AdvanceDialogProps) {
  const t = useT();
  const create = useCreateAdvance();
  const update = useUpdateAdvance();
  const pending = create.isPending || update.isPending;

  const [employeeId, setEmployeeId] = useState<number | null>(null);
  const [kind, setKind] = useState<AdvanceKind>("ADVANCE");
  const [label, setLabel] = useState("");
  const [principal, setPrincipal] = useState("");
  const [installment, setInstallment] = useState("");
  const [startMonth, setStartMonth] = useState(currentMonth());
  const [issuedOn, setIssuedOn] = useState<string | null>(todayIso());
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => {
    if (!open) return;
    setEmployeeId(editing?.employeeId ?? null);
    setKind(editing?.kind ?? "ADVANCE");
    setLabel(editing?.label ?? "");
    setPrincipal(editing ? somInput(editing.principal) : "");
    setInstallment(editing ? somInput(editing.installment) : "");
    setStartMonth(editing?.startMonth ?? currentMonth());
    setIssuedOn(editing?.issuedOn ?? todayIso());
    setSubmitted(false);
  }, [open, editing]);

  const principalMinor = editing ? editing.principal : parseSom(principal);
  const installmentMinor = parseSom(installment);
  const errors = {
    employee: submitted && !editing && employeeId === null ? t("payrollV2.validation.required") : undefined,
    label: submitted && !label.trim() ? t("payrollV2.validation.required") : undefined,
    principal: submitted && !editing && (principalMinor === null || principalMinor <= 0) ? t("payrollV2.validation.somPositive") : undefined,
    installment:
      !submitted
        ? undefined
        : installmentMinor === null || installmentMinor <= 0
          ? t("payrollV2.validation.somPositive")
          : principalMinor !== null && installmentMinor > principalMinor
            ? t("payrollV2.advances.validation.installmentTooBig")
            : undefined,
    issuedOn: submitted && !editing && !issuedOn ? t("payrollV2.validation.required") : undefined,
  };
  const valid = !Object.values(errors).some(Boolean);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (!label.trim() || installmentMinor === null || installmentMinor <= 0) return;
    if (principalMinor !== null && installmentMinor > principalMinor) return;

    if (editing) {
      update.mutate(
        { id: editing.id, patch: { label: label.trim(), installment: installmentMinor, startMonth } },
        {
          onSuccess: () => {
            toast.success(t("payrollV2.advances.toast.updated"));
            onOpenChange(false);
          },
          onError: (error) => toastError(error),
        },
      );
      return;
    }

    if (employeeId === null || principalMinor === null || principalMinor <= 0 || !issuedOn) return;
    create.mutate(
      { employeeId, kind, label: label.trim(), principal: principalMinor, installment: installmentMinor, startMonth, issuedOn },
      {
        onSuccess: (created) => {
          toast.success(t("payrollV2.advances.toast.created", { name: created.employeeName }));
          onOpenChange(false);
        },
        onError: (error) => toastError(error),
      },
    );
  };

  const left = editing ? editing.balance : principalMinor;
  const months = left && left > 0 && installmentMinor && installmentMinor > 0 ? Math.ceil(left / installmentMinor) : null;

  return (
    <Modal
      open={open}
      onOpenChange={(next) => !pending && onOpenChange(next)}
      size="lg"
      title={editing ? t("payrollV2.advances.dialog.editTitle") : t("payrollV2.advances.dialog.newTitle")}
      description={
        editing
          ? t("payrollV2.advances.dialog.editDescription", { name: editing.employeeName, kind: tEnum("payrollV2.advanceKind", editing.kind), amount: somUnit(editing.principal) })
          : t("payrollV2.advances.dialog.newDescription")
      }
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={pending}>
            {t("payrollV2.action.cancel")}
          </Button>
          <Button type="submit" loading={pending} disabled={submitted && !valid}>
            {editing ? t("payrollV2.action.save") : t("payrollV2.action.add")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-6">
        <FormGrid columns={2}>
          {!editing ? (
            <>
              <Field label={t("payrollV2.field.employee")} required error={errors.employee} className="col-span-full">
                <EmployeeSelect value={employeeId} onChange={setEmployeeId} />
              </Field>
              <GroupField label={t("payrollV2.advances.field.kind")} className="col-span-full">
                <SegmentedControl<AdvanceKind>
                  aria-label={t("payrollV2.advances.field.kind")}
                  value={kind}
                  onValueChange={setKind}
                  options={[
                    { value: "ADVANCE", label: tEnum("payrollV2.advanceKind", "ADVANCE") },
                    { value: "DEBT", label: tEnum("payrollV2.advanceKind", "DEBT") },
                  ]}
                />
              </GroupField>
            </>
          ) : null}
          <Field label={t("payrollV2.advances.field.label")} required error={errors.label} className="col-span-full">
            <Input value={label} onChange={(event) => setLabel(event.target.value)} maxLength={160} placeholder={t("payrollV2.advances.field.labelPlaceholder")} />
          </Field>
          {!editing ? (
            <Field label={t("payrollV2.advances.field.principal")} required error={errors.principal}>
              <SomInput value={principal} onChange={(event) => setPrincipal(event.target.value)} />
            </Field>
          ) : null}
          <Field label={t("payrollV2.advances.field.installment")} required error={errors.installment} className={editing ? "col-span-full" : undefined}>
            <SomInput value={installment} onChange={(event) => setInstallment(event.target.value)} />
          </Field>
          <Field label={t("payrollV2.advances.field.startMonth")} required>
            <MonthSelect value={startMonth} onValueChange={setStartMonth} back={6} ahead={12} />
          </Field>
          {!editing ? (
            <Field label={t("payrollV2.advances.field.issuedOn")} required error={errors.issuedOn}>
              <DatePicker value={issuedOn} onChange={setIssuedOn} />
            </Field>
          ) : null}
        </FormGrid>
        <Alert tone="info">
          {months !== null ? `${t("payrollV2.advances.dialog.months", { count: months })} ` : null}
          {t("payrollV2.advances.dialog.hint")}
        </Alert>
      </div>
    </Modal>
  );
}
