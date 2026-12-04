// Wide "Create Policy" drawer (frame 44): Policy / Type / Description · Accrual · Carry Over · Duration Allowed. Also edits a policy.
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Button, Drawer, Field, Input, RadioCard, RadioCardGroup, Select, type SelectOption } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { t, tEnum, useT, type MessageKey } from "@/i18n";
import { useCreatePolicy, useUpdatePolicy } from "../api/queries";
import { ACCRUAL_FREQUENCIES, ASSIGN_DATES, DURATION_ALLOWED, MONTHS, type DurationAllowed, type LeavePolicy, type LeaveType } from "../data/types";

const schema = z.object({
  name: z.string().trim().min(1, t("common.validation.required")).max(80, t("common.validation.maxLength", { max: 80 })),
  typeId: z.string().min(1, t("time-off.form.typeRequired")),
  description: z.string().trim().min(1, t("common.validation.required")).max(300, t("common.validation.maxLength", { max: 300 })),
  assignDate: z.enum(ASSIGN_DATES, { message: t("time-off.policyForm.assignDateRequired") }),
  accrualFrequency: z.enum(ACCRUAL_FREQUENCIES, { message: t("time-off.policyForm.accrualFrequencyRequired") }),
  entitlement: z.string().min(1, t("time-off.policyForm.entitlementRequired")),
  maxCarryOver: z.string().min(1, t("time-off.policyForm.maxCarryOverRequired")),
  carryOverMonth: z.enum(MONTHS, { message: t("time-off.policyForm.monthRequired") }),
  carryOverDay: z.string().min(1, t("time-off.policyForm.dayRequired")),
  durationAllowed: z.enum(DURATION_ALLOWED, { message: t("time-off.policyForm.durationAllowedRequired") }),
});

type FormValues = z.infer<typeof schema>;

const EMPTY: FormValues = {
  name: "",
  typeId: "",
  description: "",
  assignDate: "Upon join date",
  accrualFrequency: "Yearly",
  entitlement: "3",
  maxCarryOver: "3",
  carryOverMonth: "Dec",
  carryOverDay: "31",
  durationAllowed: "hourly",
};

const daysOptions = (): SelectOption[] => Array.from({ length: 31 }, (_, i) => ({ value: String(i), label: t("time-off.policyForm.daysPerYear", { count: i }) })).slice(1);
const ENTITLEMENT_OPTIONS = daysOptions();
const CARRY_OVER_OPTIONS: SelectOption[] = [{ value: "0", label: t("time-off.policyForm.noCarryOver") }, ...daysOptions()];
const MONTH_OPTIONS: SelectOption[] = MONTHS.map((month) => ({ value: month, label: tEnum("time-off.month", month) }));
const DAY_OPTIONS: SelectOption[] = Array.from({ length: 31 }, (_, i) => ({ value: String(i + 1), label: String(i + 1) }));
/** Enum literals stay as values; labels come from `tEnum(prefix, value)`. */
const enumOptions = (prefix: string, values: readonly string[]): SelectOption[] => values.map((value) => ({ value, label: tEnum(prefix, value) }));

const DURATION_DESCRIPTION: Record<DurationAllowed, MessageKey> = {
  hourly: "time-off.policyForm.hourlyDescription",
  half_day: "time-off.policyForm.halfDayDescription",
  full_day: "time-off.policyForm.fullDayDescription",
};

function SectionTitle({ children }: { children: string }) {
  return <h3 className="col-span-full -mb-1 text-lg font-semibold text-ink">{children}</h3>;
}

interface PolicyDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  policy?: LeavePolicy | null;
  /** Pre-selected type for "add policy" from a type card. */
  defaultTypeId?: string | null;
  types: readonly LeaveType[] | undefined;
}

export function PolicyDrawer({ open, onOpenChange, policy, defaultTypeId, types }: PolicyDrawerProps) {
  const t = useT();
  const create = useCreatePolicy();
  const update = useUpdatePolicy();
  const {
    control,
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  useEffect(() => {
    if (!open) return;
    reset(
      policy
        ? {
            name: policy.name,
            typeId: policy.typeId,
            description: policy.description,
            assignDate: policy.assignDate,
            accrualFrequency: policy.accrualFrequency,
            entitlement: String(policy.entitlement),
            maxCarryOver: String(policy.maxCarryOver),
            carryOverMonth: policy.carryOverMonth,
            carryOverDay: String(policy.carryOverDay),
            durationAllowed: policy.durationAllowed,
          }
        : { ...EMPTY, typeId: defaultTypeId ?? "" },
    );
  }, [open, policy, defaultTypeId, reset]);

  const pending = create.isPending || update.isPending;

  const save = (values: FormValues, assignAfter: boolean) => {
    const input = {
      name: values.name,
      typeId: values.typeId,
      description: values.description,
      eligibility: policy?.eligibility ?? t("time-off.policyForm.defaultEligibility"),
      assignDate: values.assignDate,
      accrualFrequency: values.accrualFrequency,
      entitlement: Number(values.entitlement),
      maxCarryOver: Number(values.maxCarryOver),
      carryOverMonth: values.carryOverMonth,
      carryOverDay: Number(values.carryOverDay),
      durationAllowed: values.durationAllowed,
    };
    const onSuccess = () => {
      toast.success(policy ? t("time-off.toast.policyUpdated") : t("time-off.toast.policyCreated"));
      if (assignAfter) toast.info(t("time-off.toast.assignHint"));
      onOpenChange(false);
    };
    const onError = () => toast.error(t("time-off.toast.policySaveFailed"));
    if (policy) update.mutate({ id: policy.id, input }, { onSuccess, onError });
    else create.mutate(input, { onSuccess, onError });
  };

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      size="lg"
      title={policy ? t("time-off.policyForm.titleEdit") : t("time-off.policyForm.titleNew")}
      onSubmit={handleSubmit((values) => save(values, false))}
      footer={
        <>
          <Button variant="link" className="mr-auto" disabled={pending} onClick={handleSubmit((values) => save(values, true))}>
            {t("time-off.policyForm.saveAndAssign")}
          </Button>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={pending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={pending}>
            {policy ? t("common.action.save") : t("common.action.create")}
          </Button>
        </>
      }
    >
      <FormGrid columns={2}>
        <Field label={t("time-off.policyForm.name")} required error={errors.name?.message}>
          <Input placeholder={t("time-off.policyForm.name")} {...register("name")} />
        </Field>
        <Field label={t("common.label.type")} required error={errors.typeId?.message}>
          <Controller
            control={control}
            name="typeId"
            render={({ field }) => (
              <Select placeholder={t("time-off.form.selectType")} options={(types ?? []).map((tp) => ({ value: tp.id, label: tp.name }))} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />
            )}
          />
        </Field>
        <Field label={t("common.label.description")} required error={errors.description?.message} className="col-span-full">
          <Input placeholder={t("time-off.policyForm.descriptionPlaceholder")} {...register("description")} />
        </Field>

        <SectionTitle>{t("time-off.policyForm.accrual")}</SectionTitle>
        <Field label={t("time-off.policyForm.assignDate")} required error={errors.assignDate?.message} className="col-span-full">
          <Controller
            control={control}
            name="assignDate"
            render={({ field }) => <Select options={enumOptions("time-off.assignDate", ASSIGN_DATES)} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />}
          />
        </Field>
        <Field label={t("time-off.policyForm.accrualFrequency")} required error={errors.accrualFrequency?.message}>
          <Controller
            control={control}
            name="accrualFrequency"
            render={({ field }) => <Select options={enumOptions("time-off.accrualFrequency", ACCRUAL_FREQUENCIES)} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />}
          />
        </Field>
        <Field label={t("time-off.policyForm.entitlement")} required error={errors.entitlement?.message}>
          <Controller
            control={control}
            name="entitlement"
            render={({ field }) => <Select options={ENTITLEMENT_OPTIONS} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />}
          />
        </Field>

        <SectionTitle>{t("time-off.policyForm.carryOver")}</SectionTitle>
        <Field label={t("time-off.policyForm.maxCarryOver")} required error={errors.maxCarryOver?.message}>
          <Controller
            control={control}
            name="maxCarryOver"
            render={({ field }) => <Select options={CARRY_OVER_OPTIONS} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />}
          />
        </Field>
        <Field label={t("time-off.policyForm.carryOverExpiration")} required error={errors.carryOverMonth?.message ?? errors.carryOverDay?.message}>
          <div className="grid grid-cols-2 gap-6">
            <Controller
              control={control}
              name="carryOverMonth"
              render={({ field }) => <Select aria-label={t("time-off.policyForm.expirationMonth")} options={MONTH_OPTIONS} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />}
            />
            <Controller
              control={control}
              name="carryOverDay"
              render={({ field }) => (
                <Select id="policy-carry-over-day" aria-label={t("time-off.policyForm.expirationDay")} options={DAY_OPTIONS} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />
              )}
            />
          </div>
        </Field>

        <SectionTitle>{t("time-off.policyForm.durationAllowed")}</SectionTitle>
        <Field error={errors.durationAllowed?.message} className="col-span-full">
          <Controller
            control={control}
            name="durationAllowed"
            render={({ field }) => (
              <RadioCardGroup value={field.value} onValueChange={field.onChange} aria-label={t("time-off.policyForm.durationAllowed")}>
                {DURATION_ALLOWED.map((value) => (
                  <RadioCard key={value} value={value} label={tEnum("time-off.durationAllowed", value)} description={t(DURATION_DESCRIPTION[value])} />
                ))}
              </RadioCardGroup>
            )}
          />
        </Field>
      </FormGrid>
    </Drawer>
  );
}
