import { useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button, Drawer, Field, Input, Select } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { t, tEnum, useT } from "@/i18n";
import { formatMoney } from "@/lib/format";
import type { BillingCycle, Plan } from "../data/types";
import { PlanCard, planUnitPrice } from "./PlanCard";

const schema = z.object({
  employees: z.coerce.number<number>().int(t("settings.amount.validation.integer")).min(1, t("settings.amount.validation.min")).max(10000, t("settings.amount.validation.max")),
  cycle: z.enum(["monthly", "annual"]),
});
type FormValues = z.infer<typeof schema>;

export interface AmountDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  plan: Plan | null;
  initialCycle: BillingCycle;
  onContinue: (values: { plan: Plan; employees: number; cycle: BillingCycle }) => void;
}

/** Frame 122 — "Amount of subscription": the chosen plan, number of employees and billing cycle. */
export function AmountDrawer({ open, onOpenChange, plan, initialCycle, onContinue }: AmountDrawerProps) {
  const t = useT();
  const [collapsed, setCollapsed] = useState(false);
  const {
    register,
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { employees: 1, cycle: initialCycle } });

  useEffect(() => {
    if (open) {
      reset({ employees: 1, cycle: initialCycle });
      setCollapsed(false);
    }
  }, [open, initialCycle, reset]);

  const cycle = watch("cycle");
  const unit = plan ? planUnitPrice(plan, cycle) : 0;
  const unitHint = cycle === "annual" ? t("settings.amount.unitAnnual", { price: formatMoney(unit * 12) }) : t("settings.amount.unitMonthly", { price: formatMoney(unit) });

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      width={600}
      title={t("settings.amount.title")}
      onSubmit={handleSubmit((values) => plan && onContinue({ plan, employees: values.employees, cycle: values.cycle }))}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit">{t("common.action.continue")}</Button>
        </>
      }
    >
      {plan ? <PlanCard plan={plan} cycle={cycle} collapsed={collapsed} onToggleCollapsed={() => setCollapsed((c) => !c)} className="mb-7" /> : null}
      <FormGrid>
        <Field label={t("settings.amount.employees")} required error={errors.employees?.message}>
          <Input type="number" min={1} inputMode="numeric" {...register("employees")} />
        </Field>
        <Field label={t("settings.amount.cycle")} required error={errors.cycle?.message} hint={unitHint}>
          <Controller
            control={control}
            name="cycle"
            render={({ field }) => (
              <Select
                options={[
                  { value: "monthly", label: tEnum("settings.billingCycle", "monthly") },
                  { value: "annual", label: tEnum("settings.billingCycle", "annual") },
                ]}
                value={field.value}
                onValueChange={field.onChange}
                onBlur={field.onBlur}
              />
            )}
          />
        </Field>
      </FormGrid>
    </Drawer>
  );
}
