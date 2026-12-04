// Frame 56 — Settings → General: currency + "Oylik maoshni hisoblash asosi" (gray filled selects) with the info helper.
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Info } from "lucide-react";
import { toast } from "sonner";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { FormGrid } from "@/components/shared/page";
import { t, tEnum, useT } from "@/i18n";
import type { PayrollSettings, SalaryBasis } from "../data/types";
import { useUpdatePayrollSettings } from "../api/queries";

/** ISO currency codes are not translated. */
const CURRENCIES = ["UZS", "USD", "EUR", "RUB"].map((code) => ({ value: code, label: code }));

const BASIS_VALUES: SalaryBasis[] = ["fixed-day", "calendar-day"];
const BASIS_OPTIONS = BASIS_VALUES.map((value) => ({ value, label: tEnum("payroll.salaryBasis", value) }));

const WORKING_DAYS = [20, 21, 22, 23, 24, 25, 26].map((days) => ({ value: String(days), label: t("payroll.general.workingDays", { days }) }));

const schema = z.object({
  currency: z.string().min(1, t("common.validation.required")),
  salaryBasis: z.enum(["fixed-day", "calendar-day"]),
  workingDays: z.string().min(1, t("payroll.general.workingDaysRequired")),
});
type FormValues = z.infer<typeof schema>;

const toValues = (settings: PayrollSettings): FormValues => ({
  currency: settings.currency,
  salaryBasis: settings.salaryBasis,
  workingDays: String(settings.workingDays),
});

export function GeneralSettingsForm({ settings }: { settings: PayrollSettings }) {
  const t = useT();
  const update = useUpdatePayrollSettings();
  const {
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors, isDirty },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: toValues(settings) });

  useEffect(() => {
    reset(toValues(settings));
  }, [settings, reset]);

  const basis = watch("salaryBasis");

  const save = handleSubmit((values) => {
    update.mutate(
      { currency: values.currency, salaryBasis: values.salaryBasis, workingDays: Number(values.workingDays) },
      {
        onSuccess: () => toast.success(t("payroll.general.toast.saved")),
        onError: () => toast.error(t("payroll.settings.toast.saveFailed")),
      },
    );
  });

  return (
    <form onSubmit={save} noValidate className="flex flex-col gap-7">
      <h2 className="text-xl font-semibold text-ink">{t("payroll.general.title")}</h2>
      <FormGrid>
        <Field label={t("payroll.general.currency")} required error={errors.currency?.message}>
          <Controller
            control={control}
            name="currency"
            render={({ field }) => (
              <Select variant="filled" options={CURRENCIES} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("payroll.general.currencyPlaceholder")} />
            )}
          />
        </Field>
        <Field label={t("payroll.general.salaryBasis")} tip={t("payroll.tip.salaryBasis")} required error={errors.salaryBasis?.message ?? errors.workingDays?.message}>
          <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
            <Controller
              control={control}
              name="salaryBasis"
              render={({ field }) => <Select variant="filled" options={BASIS_OPTIONS} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />}
            />
            <Controller
              control={control}
              name="workingDays"
              render={({ field }) => (
                <Select
                  id="payroll-working-days"
                  aria-label={t("payroll.general.workingDaysAria")}
                  variant="filled"
                  options={WORKING_DAYS}
                  value={field.value}
                  onValueChange={field.onChange}
                  onBlur={field.onBlur}
                  disabled={basis === "calendar-day"}
                />
              )}
            />
          </div>
          <p className="mt-4 flex items-start gap-2 text-sm font-medium text-ink-2">
            <Info className="mt-0.5 size-4 shrink-0 text-ink-3" strokeWidth={1.75} aria-hidden />
            <span>{t("payroll.general.prorateHint")}</span>
          </p>
        </Field>
      </FormGrid>
      <div className="flex justify-end gap-4 border-t border-line pt-6">
        <Button variant="secondary" size="md" className="min-w-[132px]" disabled={!isDirty || update.isPending} onClick={() => reset(toValues(settings))}>
          {t("common.action.cancel")}
        </Button>
        <Button type="submit" size="md" className="min-w-[132px]" loading={update.isPending} disabled={!isDirty}>
          {t("common.action.saveChanges")}
        </Button>
      </div>
    </form>
  );
}
