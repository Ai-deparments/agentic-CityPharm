// A salary change for one person, from a chosen day (default: the 1st of next month). The month is split by the calendar
// days each salary is in force (decision 018, second round 18.11); a day inside a closed month is refused by the server
// (409 `closed_month`), whose difference is a correction in the next open month. Never for oneself (403).
import { useEffect, useState, type FormEvent } from "react";
import { addMonths, format, startOfMonth } from "date-fns";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Modal } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { FormGrid } from "@/components/shared/page";
import { useT } from "@/i18n";
import { useSaveSalaryChange } from "../../api/queries-v2";
import { parseSom, somUnit, toastError } from "../../lib/v2";
import { SomInput } from "./fields";

/** The 1st of the month after today, "YYYY-MM-DD": the usual day a new salary starts. */
export const firstOfNextMonth = () => format(startOfMonth(addMonths(new Date(), 1)), "yyyy-MM-dd");

export interface SalaryChangeDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  employeeRef: string;
  name: string;
  /** The salary in force today (minor units), when the server says it. */
  inForce?: number | null;
}

export function SalaryChangeDialog({ open, onOpenChange, employeeRef, name, inForce }: SalaryChangeDialogProps) {
  const t = useT();
  const save = useSaveSalaryChange();
  const [amount, setAmount] = useState("");
  const [from, setFrom] = useState<string | null>(firstOfNextMonth());
  const [reason, setReason] = useState("");
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => {
    if (open) {
      setAmount("");
      setFrom(firstOfNextMonth());
      setReason("");
      setSubmitted(false);
    }
  }, [open]);

  const minor = parseSom(amount);
  const amountError = !submitted ? undefined : !amount.trim() ? t("payrollV2.validation.required") : minor === null || minor <= 0 ? t("payrollV2.validation.somPositive") : undefined;
  const fromError = submitted && !from ? t("payrollV2.validation.required") : undefined;
  const reasonError = submitted && !reason.trim() ? t("payrollV2.validation.required") : undefined;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (minor === null || minor <= 0 || !from || !reason.trim()) return;
    save.mutate(
      { employeeRef, baseSalary: minor, salaryEffectiveFrom: from, salaryReason: reason.trim() },
      {
        onSuccess: () => {
          toast.success(t("payrollV2.salary.toast.saved"));
          onOpenChange(false);
        },
        onError: (error) => toastError(error),
      },
    );
  };

  return (
    <Modal
      open={open}
      onOpenChange={(next) => !save.isPending && onOpenChange(next)}
      size="lg"
      title={t("payrollV2.salary.title")}
      description={name}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={save.isPending}>
            {t("payrollV2.action.cancel")}
          </Button>
          <Button type="submit" loading={save.isPending}>
            {t("payrollV2.salary.submit")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-6">
        <Alert tone="info">{t("payrollV2.salary.explain")}</Alert>
        {inForce !== undefined && inForce !== null ? (
          <p className="text-sm font-medium text-ink-2">
            {t("payrollV2.salary.inForce")}: {somUnit(inForce)}
          </p>
        ) : null}
        <FormGrid columns={2}>
          <Field label={t("payrollV2.salary.amount")} required error={amountError}>
            <SomInput value={amount} onChange={(event) => setAmount(event.target.value)} />
          </Field>
          <Field label={t("payrollV2.salary.from")} required error={fromError} hint={t("payrollV2.salary.fromHint")}>
            <DatePicker value={from} onChange={setFrom} />
          </Field>
          <Field label={t("payrollV2.salary.reason")} required error={reasonError} className="col-span-full">
            <Textarea rows={3} value={reason} onChange={(event) => setReason(event.target.value)} placeholder={t("payrollV2.salary.reasonPlaceholder")} />
          </Field>
        </FormGrid>
      </div>
    </Modal>
  );
}
