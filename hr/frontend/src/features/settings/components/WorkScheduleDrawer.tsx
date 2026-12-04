import { useEffect, useMemo } from "react";
import { Controller, useFieldArray, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { t, tEnum, useT } from "@/i18n";
import { Clock, Timer } from "lucide-react";
import { Button, DatePicker, Drawer, Field, Input, RadioCard, RadioCardGroup, Switch } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { useWorkScheduleMutations } from "../api/queries";
import { formatMinutes, parseClock, parseDuration, toHoursText } from "../data/format";
import { WEEKDAYS } from "../data/seed";
import type { ScheduleDay, ScheduleType, WorkSchedule } from "../data/types";

const daySchema = z.object({
  day: z.enum(WEEKDAYS),
  enabled: z.boolean(),
  hours: z.string(),
  start: z.string(),
  end: z.string(),
});

const schema = z
  .object({
    name: z.string().trim().min(2, t("settings.schedules.validation.name")),
    effectiveFrom: z.string().min(1, t("settings.schedules.validation.effectiveFrom")),
    standardHours: z.string().refine((v) => v.trim() === "" || parseDuration(v) !== null, t("settings.schedules.validation.format")),
    type: z.enum(["duration", "clock"]),
    days: z.array(daySchema),
  })
  .superRefine((values, ctx) => {
    if (!values.days.some((d) => d.enabled)) {
      ctx.addIssue({ code: "custom", message: t("settings.schedules.validation.atLeastOneDay"), path: ["days"] });
    }
    values.days.forEach((d, index) => {
      if (!d.enabled) return;
      if (values.type === "duration") {
        const minutes = parseDuration(d.hours);
        if (minutes === null || minutes <= 0 || minutes > 24 * 60) ctx.addIssue({ code: "custom", message: t("settings.schedules.validation.format"), path: ["days", index, "hours"] });
      } else {
        const start = parseClock(d.start);
        const end = parseClock(d.end);
        if (start === null) ctx.addIssue({ code: "custom", message: t("settings.schedules.validation.clock"), path: ["days", index, "start"] });
        if (end === null) ctx.addIssue({ code: "custom", message: t("settings.schedules.validation.clock"), path: ["days", index, "end"] });
        if (start !== null && end !== null && end <= start) ctx.addIssue({ code: "custom", message: t("settings.schedules.validation.endAfterStart"), path: ["days", index, "end"] });
      }
    });
  });
type FormValues = z.infer<typeof schema>;

const emptyDays = (): FormValues["days"] =>
  WEEKDAYS.map((day) => ({ day, enabled: day !== "Saturday" && day !== "Sunday", hours: "8:00", start: "09:00", end: "17:00" }));

const fromSchedule = (schedule: WorkSchedule): FormValues => ({
  name: schedule.name,
  effectiveFrom: schedule.effectiveFrom,
  standardHours: toHoursText(schedule.standardMinutesPerDay),
  type: schedule.type,
  days: WEEKDAYS.map((day) => {
    const found = schedule.days.find((d) => d.day === day);
    return { day, enabled: found?.enabled ?? false, hours: toHoursText(found?.minutes ?? 480), start: found?.start ?? "09:00", end: found?.end ?? "17:00" };
  }),
});

function dayMinutes(type: ScheduleType, d: FormValues["days"][number]): number {
  if (!d.enabled) return 0;
  if (type === "duration") return parseDuration(d.hours) ?? 0;
  const start = parseClock(d.start);
  const end = parseClock(d.end);
  return start !== null && end !== null && end > start ? end - start : 0;
}

export interface WorkScheduleDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  schedule: WorkSchedule | null;
}

/** Frame 113 — "Add New Work Schedule" wide drawer with schedule-type radio cards, per-day rows and a running total in the footer. */
export function WorkScheduleDrawer({ open, onOpenChange, schedule }: WorkScheduleDrawerProps) {
  const t = useT();
  const { create, update } = useWorkScheduleMutations();
  const {
    register,
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { name: "", effectiveFrom: "", standardHours: "8:00", type: "duration", days: emptyDays() },
  });
  const { fields } = useFieldArray({ control, name: "days" });

  useEffect(() => {
    if (open) reset(schedule ? fromSchedule(schedule) : { name: "", effectiveFrom: "", standardHours: "8:00", type: "duration", days: emptyDays() });
  }, [open, schedule, reset]);

  const type = watch("type");
  const days = watch("days");
  const total = useMemo(() => days.reduce((sum, d) => sum + dayMinutes(type, d), 0), [days, type]);
  const pending = create.isPending || update.isPending;
  const daysError = errors.days?.root?.message ?? (typeof errors.days?.message === "string" ? errors.days.message : undefined);

  const submit = handleSubmit((values) => {
    const payloadDays: ScheduleDay[] = values.days.map((d) => ({
      day: d.day,
      enabled: d.enabled,
      minutes: dayMinutes(values.type, { ...d, enabled: true }),
      start: d.start,
      end: d.end,
    }));
    const payload = {
      name: values.name,
      effectiveFrom: values.effectiveFrom,
      standardMinutesPerDay: parseDuration(values.standardHours) ?? 480,
      type: values.type,
      days: payloadDays,
    };
    if (schedule) {
      update.mutate(
        { id: schedule.id, patch: payload },
        {
          onSuccess: (saved) => {
            toast.success(t("settings.schedules.toast.updated", { name: saved.name }));
            onOpenChange(false);
          },
          onError: () => toast.error(t("settings.schedules.toast.updateFailed")),
        },
      );
    } else {
      create.mutate(
        { ...payload, isDefault: false, active: true },
        {
          onSuccess: (saved) => {
            toast.success(t("settings.schedules.toast.created", { name: saved.name }));
            onOpenChange(false);
          },
          onError: () => toast.error(t("settings.schedules.toast.createFailed")),
        },
      );
    }
  });

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      size="lg"
      title={schedule ? t("settings.schedules.drawer.editTitle") : t("settings.schedules.drawer.createTitle")}
      onSubmit={submit}
      className="shadow-[0_-8px_24px_-12px_rgb(18_24_40/0.12)]"
      footer={
        <>
          <span className="mr-auto flex items-center gap-2 text-base font-semibold text-ink">
            {t("settings.schedules.drawer.total")}<span className="text-brand">{formatMinutes(total)}</span>
          </span>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={pending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={pending}>
            {schedule ? t("common.action.save") : t("common.action.create")}
          </Button>
        </>
      }
    >
      <FormGrid columns={2}>
        <Field label={t("settings.schedules.drawer.name")} required error={errors.name?.message} className="col-span-full">
          <Input placeholder={t("settings.schedules.drawer.namePlaceholder")} {...register("name")} />
        </Field>
        <Field label={t("settings.schedules.effectiveFrom")} required error={errors.effectiveFrom?.message}>
          <Controller control={control} name="effectiveFrom" render={({ field }) => <DatePicker value={field.value || null} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />} />
        </Field>
        <Field label={t("settings.schedules.standardHours")} error={errors.standardHours?.message}>
          <Input placeholder="8:00" trailing={<Timer />} {...register("standardHours")} />
        </Field>
      </FormGrid>

      <h3 className="mb-5 mt-8 text-lg font-semibold text-ink">{t("settings.schedules.drawer.typeHeading")}</h3>
      <Controller
        control={control}
        name="type"
        render={({ field }) => (
          <div className="grid grid-cols-2 gap-x-6 gap-y-3">
            <RadioCardGroup value={field.value} onValueChange={field.onChange} columns={2} aria-label={t("settings.schedules.drawer.typeHeading")} className="col-span-full gap-6">
              <RadioCard value="duration" label={tEnum("settings.scheduleType", "duration")} />
              <RadioCard value="clock" label={tEnum("settings.scheduleType", "clock")} />
            </RadioCardGroup>
            <p className="text-xs font-medium leading-[18px] text-ink-2">{t("settings.schedules.drawer.durationHint")}</p>
            <p className="text-xs font-medium leading-[18px] text-ink-2">{t("settings.schedules.drawer.clockHint")}</p>
          </div>
        )}
      />

      <h3 className="mb-4 mt-8 text-lg font-semibold text-ink">{t("settings.schedules.drawer.workingTime")}</h3>
      {daysError ? <p className="mb-3 text-xs font-medium text-danger">{daysError}</p> : null}
      <div className="rounded-sm">
        <div className={`grid ${type === "duration" ? "grid-cols-[1fr_1fr]" : "grid-cols-[1fr_1fr_1fr]"} rounded-sm bg-subtle px-5 py-5 text-xs font-semibold text-ink-3`}>
          <span>{t("settings.schedules.drawer.workingDay")}</span>
          {type === "duration" ? <span>{t("settings.schedules.drawer.time")}</span> : <><span>{t("settings.schedules.drawer.start")}</span><span>{t("settings.schedules.drawer.end")}</span></>}
        </div>
        <div className="flex flex-col divide-y divide-line">
          {fields.map((row, index) => {
            const enabled = days[index]?.enabled ?? false;
            const rowError = errors.days?.[index];
            return (
              <div key={row.id} className={`grid ${type === "duration" ? "grid-cols-[1fr_1fr]" : "grid-cols-[1fr_1fr_1fr]"} items-center gap-x-4 px-5 py-3`}>
                <Controller
                  control={control}
                  name={`days.${index}.enabled`}
                  render={({ field }) => <Switch label={tEnum("settings.weekday", row.day)} labelSide="right" checked={field.value} onCheckedChange={field.onChange} className="gap-5 [&>label]:font-semibold" />}
                />
                {type === "duration" ? (
                  <Input aria-label={t("settings.schedules.drawer.dayTimeAria", { day: tEnum("settings.weekday", row.day) })} placeholder="8:00" trailing={<Clock />} disabled={!enabled} invalid={Boolean(rowError?.hours)} {...register(`days.${index}.hours`)} />
                ) : (
                  <>
                    <Input aria-label={t("settings.schedules.drawer.dayStartAria", { day: tEnum("settings.weekday", row.day) })} placeholder="09:00" trailing={<Clock />} disabled={!enabled} invalid={Boolean(rowError?.start)} {...register(`days.${index}.start`)} />
                    <Input aria-label={t("settings.schedules.drawer.dayEndAria", { day: tEnum("settings.weekday", row.day) })} placeholder="17:00" trailing={<Clock />} disabled={!enabled} invalid={Boolean(rowError?.end)} {...register(`days.${index}.end`)} />
                  </>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </Drawer>
  );
}
