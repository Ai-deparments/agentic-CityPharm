// "Add Type" drawer (frame 43), also used to edit a type. "Hours" is a no-reference addition next to "Days".
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Button, Drawer, Field, Input, RadioCard, RadioCardGroup } from "@/components/ui";
import { FormGrid, isLocked } from "@/components/shared";
import { t, tEnum, useT } from "@/i18n";
import { useCreateLeaveType, useUpdateLeaveType } from "../api/queries";
import type { LeaveType } from "../data/types";

const schema = z.object({
  name: z.string().trim().min(1, t("common.validation.required")).max(60, t("common.validation.maxLength", { max: 60 })),
  paid: z.enum(["paid", "unpaid"], { message: t("time-off.typeForm.paidRequired") }),
  unit: z.enum(["days", "hours"], { message: t("time-off.typeForm.unitRequired") }),
});

type FormValues = z.infer<typeof schema>;
const EMPTY: FormValues = { name: "", paid: "unpaid", unit: "days" };

interface TypeDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  type?: LeaveType | null;
}

export function TypeDrawer({ open, onOpenChange, type }: TypeDrawerProps) {
  const t = useT();
  const lockHint = (key: string) => (isLocked(type, key) ? t("common.source.lockedHint") : undefined);
  const create = useCreateLeaveType();
  const update = useUpdateLeaveType();
  const {
    control,
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  useEffect(() => {
    if (open) reset(type ? { name: type.name, paid: type.paid ? "paid" : "unpaid", unit: type.unit } : EMPTY);
  }, [open, type, reset]);

  const pending = create.isPending || update.isPending;

  const submit = handleSubmit((values) => {
    const input = { name: values.name, paid: values.paid === "paid", unit: values.unit, enabled: type?.enabled ?? true };
    const onSuccess = () => {
      toast.success(type ? t("time-off.toast.typeUpdated") : t("time-off.toast.typeAdded"));
      onOpenChange(false);
    };
    const onError = () => toast.error(t("time-off.toast.typeSaveFailed"));
    if (type) update.mutate({ id: type.id, input }, { onSuccess, onError });
    else create.mutate(input, { onSuccess, onError });
  });

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={type ? t("time-off.typeForm.titleEdit") : t("time-off.typeForm.titleNew")}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={pending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={pending}>
            {type ? t("common.action.save") : t("common.action.add")}
          </Button>
        </>
      }
    >
      <FormGrid>
        <Field label={t("time-off.typeForm.name")} required error={errors.name?.message} hint={lockHint("name")}>
          <Input placeholder={t("time-off.typeForm.name")} readOnly={isLocked(type, "name")} {...register("name")} />
        </Field>
        <Field label={t("time-off.typeForm.paid")} required error={errors.paid?.message} hint={lockHint("paid")}>
          <Controller
            control={control}
            name="paid"
            render={({ field }) => (
              <RadioCardGroup columns={2} value={field.value} onValueChange={isLocked(type, "paid") ? () => undefined : field.onChange} aria-label={t("time-off.typeForm.paid")}>
                <RadioCard value="paid" label={tEnum("time-off.paid", "paid")} />
                <RadioCard value="unpaid" label={tEnum("time-off.paid", "unpaid")} />
              </RadioCardGroup>
            )}
          />
        </Field>
        <Field label={t("time-off.typeForm.unit")} required error={errors.unit?.message} hint={lockHint("unit")}>
          <Controller
            control={control}
            name="unit"
            render={({ field }) => (
              <RadioCardGroup columns={1} value={field.value} onValueChange={isLocked(type, "unit") ? () => undefined : field.onChange} aria-label={t("time-off.typeForm.unit")}>
                <RadioCard value="days" label={tEnum("time-off.unit", "days")} />
                <RadioCard value="hours" label={tEnum("time-off.unit", "hours")} description={t("time-off.typeForm.hoursDescription")} />
              </RadioCardGroup>
            )}
          />
        </Field>
      </FormGrid>
    </Drawer>
  );
}
