// "New Holiday" drawer (frame 41), also used to edit a holiday.
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Button, DatePicker, Drawer, Field, Input } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { t, useT } from "@/i18n";
import { useCreateHoliday, useUpdateHoliday } from "../api/queries";
import type { Holiday } from "../data/types";

const schema = z
  .object({
    name: z.string().trim().min(1, t("common.validation.required")).max(120, t("common.validation.maxLength", { max: 120 })),
    from: z.string().min(1, t("time-off.form.fromRequired")),
    to: z.string().min(1, t("time-off.form.toRequired")),
  })
  .refine((value) => !value.from || !value.to || value.to >= value.from, { path: ["to"], message: t("common.validation.endBeforeStart") });

type FormValues = z.infer<typeof schema>;
const EMPTY: FormValues = { name: "", from: "", to: "" };

interface HolidayDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  holiday?: Holiday | null;
}

export function HolidayDrawer({ open, onOpenChange, holiday }: HolidayDrawerProps) {
  const t = useT();
  const create = useCreateHoliday();
  const update = useUpdateHoliday();
  const {
    control,
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  useEffect(() => {
    if (open) reset(holiday ? { name: holiday.name, from: holiday.from, to: holiday.to } : EMPTY);
  }, [open, holiday, reset]);

  const pending = create.isPending || update.isPending;

  const submit = handleSubmit((values) => {
    const onSuccess = () => {
      toast.success(holiday ? t("time-off.toast.holidayUpdated") : t("time-off.toast.holidayAdded"));
      onOpenChange(false);
    };
    const onError = () => toast.error(t("time-off.toast.holidaySaveFailed"));
    if (holiday) update.mutate({ id: holiday.id, input: values }, { onSuccess, onError });
    else create.mutate(values, { onSuccess, onError });
  });

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={holiday ? t("time-off.holidays.drawerEdit") : t("time-off.holidays.new")}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={pending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={pending}>
            {holiday ? t("common.action.save") : t("common.action.add")}
          </Button>
        </>
      }
    >
      <FormGrid>
        <Field label={t("time-off.holidays.name")} required error={errors.name?.message}>
          <Input placeholder={t("time-off.holidays.name")} {...register("name")} />
        </Field>
        <div className="grid grid-cols-2 gap-6">
          <Field label={t("common.label.from")} required error={errors.from?.message}>
            <Controller control={control} name="from" render={({ field }) => <DatePicker value={field.value || null} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />} />
          </Field>
          <Field label={t("common.label.to")} required error={errors.to?.message}>
            <Controller control={control} name="to" render={({ field }) => <DatePicker value={field.value || null} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />} />
          </Field>
        </div>
      </FormGrid>
    </Drawer>
  );
}
