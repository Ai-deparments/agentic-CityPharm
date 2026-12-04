// Frame 50, rebuilt without the source overlap: hours calculation / start date + approval cycle / repeat on + location, with a save button.
import { useEffect, useMemo } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { parseISO } from "date-fns";
import { toast } from "sonner";
import { Button, Card, CardHeader, DatePicker, Field, Select, Switch } from "@/components/ui";
import { FormGrid } from "@/components/shared";

import { namesOf, useDirectory } from "@/lib/directory";
import { t as translate, tEnum, useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import { useAttendanceSettings, useUpdateSettings } from "../api/hooks";
import type { AttendanceSettings, CycleUnit, HoursCalculation } from "../data/types";

const buildSchema = () =>
  z.object({
    hoursCalculation: z.enum(["EVERY_VALID", "FIRST_LAST"]),
    startDate: z.string().min(1, translate("attendance.general.startDateRequired")),
    cycleEvery: z.string().min(1, translate("common.validation.required")),
    cycleUnit: z.enum(["WEEKLY", "MONTHLY"]),
    repeatOn: z.string().min(1, translate("attendance.general.repeatOnRequired")),
    location: z.string(),
  });
type FormValues = z.infer<ReturnType<typeof buildSchema>>;

const HOURS_CALCULATIONS: HoursCalculation[] = ["EVERY_VALID", "FIRST_LAST"];
const CYCLE_UNITS: CycleUnit[] = ["WEEKLY", "MONTHLY"];
const EVERY_OPTIONS = ["1", "2", "3", "4", "6", "12"].map((value) => ({ value, label: value }));
/** Stored enum-like values (`repeatOn`), never translated; labels via `attendance.weekday.*`. */
const WEEKDAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"];

const toForm = (s: AttendanceSettings): FormValues => ({
  hoursCalculation: s.hoursCalculation,
  startDate: s.startDate,
  cycleEvery: String(s.cycleEvery),
  cycleUnit: s.cycleUnit,
  repeatOn: s.repeatOn,
  location: s.location,
});

const repeatOptions = (unit: CycleUnit, startDate: string) => {
  if (unit === "WEEKLY") return WEEKDAYS.map((day) => ({ value: day, label: translate("attendance.general.repeatWeekly", { day: tEnum("attendance.weekday", day) }) }));
  const startDay = startDate ? parseISO(startDate).getDate() : 1;
  const days = Array.from(new Set([startDay, 1, 15, 25])).sort((a, b) => a - b);
  return [...days.map((d) => ({ value: String(d), label: translate("attendance.general.repeatMonthly", { day: d }) })), { value: "LAST", label: translate("attendance.general.repeatMonthlyLast") }];
};

/** «Selfi majburiy»: «Keldim» / «Ketdim» in the Mini App only with a selfie (owner 21.11, on by default). Saved on switch. */
function PhotoRequiredCard() {
  const t = useT();
  const { data, isLoading } = useAttendanceSettings();
  const update = useUpdateSettings();
  const on = data?.photoRequired ?? true;
  return (
    <Card padding="lg" className="flex flex-col gap-4">
      <CardHeader title={t("attendance.photo.title")} description={t("attendance.photo.description")} />
      <Switch
        label={t("attendance.photo.switch")}
        checked={on}
        disabled={isLoading || update.isPending}
        onCheckedChange={(next) =>
          update.mutate(
            { photoRequired: next },
            {
              onSuccess: () => toast.success(t(next ? "attendance.photo.savedOn" : "attendance.photo.savedOff")),
              onError: (error) => toast.error(t("attendance.photo.saveError"), { description: error.message }),
            },
          )
        }
      />
    </Card>
  );
}

export function GeneralSettingsSection() {
  return (
    <div className="flex flex-col gap-6">
      <GeneralSettingsForm />
      <PhotoRequiredCard />
    </div>
  );
}

function GeneralSettingsForm() {
  const directory = useDirectory();
  const OFFICES = namesOf(directory.offices);
  const t = useT();
  const schema = useMemo(buildSchema, [t]);
  const { data, isLoading } = useAttendanceSettings();
  const update = useUpdateSettings();
  const {
    control,
    handleSubmit,
    reset,
    watch,
    setValue,
    formState: { errors, isDirty },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: data ? toForm(data) : undefined });

  useEffect(() => {
    if (data) reset(toForm(data));
  }, [data, reset]);

  const hoursOptions = useMemo(() => HOURS_CALCULATIONS.map((value) => ({ value, label: tEnum("attendance.hoursCalculation", value) })), [t]);
  const unitOptions = useMemo(() => CYCLE_UNITS.map((value) => ({ value, label: tEnum("attendance.cycleUnit", value) })), [t]);
  const locationOptions = useMemo(() => [{ value: "", label: t("common.label.allOffices") }, ...OFFICES.map((office) => ({ value: office, label: office }))], [t]);

  const unit = watch("cycleUnit");
  const startDate = watch("startDate");
  const options = useMemo(() => repeatOptions(unit ?? "MONTHLY", startDate ?? ""), [unit, startDate, t]);
  const repeatOn = watch("repeatOn");
  useEffect(() => {
    if (repeatOn && !options.some((o) => o.value === repeatOn)) setValue("repeatOn", options[0]?.value ?? "", { shouldDirty: true });
  }, [options, repeatOn, setValue]);

  const onSubmit = (values: FormValues) =>
    update.mutate(
      { ...values, cycleEvery: Number(values.cycleEvery) },
      {
        onSuccess: () =>
          toast.success(t("attendance.general.saved"), {
            description: t("attendance.general.savedDescription", { date: formatDate(values.startDate), every: values.cycleEvery, unit: values.cycleUnit === "WEEKLY" ? t("attendance.general.unitWeek") : t("attendance.general.unitMonth") }),
          }),
        onError: (error) => toast.error(t("attendance.general.saveError"), { description: error.message }),
      },
    );

  return (
    <Card padding="lg" className="flex flex-col gap-6">
      <CardHeader title={t("attendance.settings.section.general")} />
      <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-8" aria-busy={isLoading}>
        <FormGrid columns={2}>
          <Field label={t("attendance.general.hoursCalculation")} required className="col-span-full" error={errors.hoursCalculation?.message}>
            <Controller control={control} name="hoursCalculation" render={({ field }) => <Select variant="filled" options={hoursOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} disabled={isLoading} />} />
          </Field>
          <Field label={t("attendance.general.startDate")} required error={errors.startDate?.message}>
            <Controller control={control} name="startDate" render={({ field }) => <DatePicker value={field.value} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} disabled={isLoading} />} />
          </Field>
          <Field label={t("attendance.general.approvalCycle")} tip={t("attendance.tip.approvalCycle")} required error={errors.cycleEvery?.message ?? errors.cycleUnit?.message}>
            <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)] gap-4">
              <Controller control={control} name="cycleEvery" render={({ field }) => <Select aria-label={t("attendance.general.cycleLength")} options={EVERY_OPTIONS} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} disabled={isLoading} />} />
              <Controller control={control} name="cycleUnit" render={({ field }) => <Select id="cycle-unit" aria-label={t("attendance.general.cycleUnit")} options={unitOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} disabled={isLoading} />} />
            </div>
          </Field>
          <Field label={t("attendance.general.repeatOn")} required error={errors.repeatOn?.message}>
            <Controller control={control} name="repeatOn" render={({ field }) => <Select options={options} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} disabled={isLoading} />} />
          </Field>
          <Field label={t("attendance.general.location")} required error={errors.location?.message}>
            <Controller control={control} name="location" render={({ field }) => <Select variant="filled" options={locationOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} disabled={isLoading} />} />
          </Field>
        </FormGrid>
        <div className="flex justify-end gap-4">
          <Button variant="secondary" disabled={!isDirty || update.isPending} onClick={() => data && reset(toForm(data))}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={update.isPending} disabled={isLoading}>
            {t("common.action.saveChanges")}
          </Button>
        </div>
      </form>
    </Card>
  );
}
