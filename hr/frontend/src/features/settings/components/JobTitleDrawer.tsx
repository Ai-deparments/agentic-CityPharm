import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { t, useT } from "@/i18n";
import { Button, Drawer, Field, Input, Switch } from "@/components/ui";
import { FormGrid, isLocked } from "@/components/shared";
import { useJobTitleMutations } from "../api/queries";
import type { JobTitle } from "../data/types";

const schema = z.object({
  title: z.string().trim().min(2, t("settings.jobTitles.validation.title")).max(60, t("common.validation.maxLength", { max: 60 })),
  active: z.boolean(),
});
type FormValues = z.infer<typeof schema>;

export interface JobTitleDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  jobTitle: JobTitle | null;
}

/** No reference frame exists for the job-title form — a minimal single-column drawer (title + active). */
export function JobTitleDrawer({ open, onOpenChange, jobTitle }: JobTitleDrawerProps) {
  const t = useT();
  const { create, update } = useJobTitleMutations();
  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { title: "", active: true } });

  useEffect(() => {
    if (open) reset(jobTitle ? { title: jobTitle.title, active: jobTitle.active } : { title: "", active: true });
  }, [open, jobTitle, reset]);

  const pending = create.isPending || update.isPending;

  const submit = handleSubmit((values) => {
    if (jobTitle) {
      update.mutate(
        { id: jobTitle.id, patch: values },
        {
          onSuccess: (saved) => {
            toast.success(t("settings.jobTitles.toast.updated", { title: saved.title }));
            onOpenChange(false);
          },
          onError: () => toast.error(t("settings.jobTitles.toast.updateFailed")),
        },
      );
    } else {
      create.mutate(values, {
        onSuccess: (saved) => {
          toast.success(t("settings.jobTitles.toast.created", { title: saved.title }));
          onOpenChange(false);
        },
        onError: () => toast.error(t("settings.jobTitles.toast.createFailed")),
      });
    }
  });

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={jobTitle ? t("settings.jobTitles.drawer.editTitle") : t("settings.jobTitles.drawer.createTitle")}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={pending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={pending}>
            {jobTitle ? t("common.action.save") : t("common.action.create")}
          </Button>
        </>
      }
    >
      <FormGrid>
        <Field label={t("common.label.jobTitle")} required error={errors.title?.message} hint={isLocked(jobTitle, "title") ? t("common.source.lockedHint") : undefined}>
          <Input placeholder={t("settings.jobTitles.drawer.placeholder")} autoFocus readOnly={isLocked(jobTitle, "title")} {...register("title")} />
        </Field>
        <Controller control={control} name="active" render={({ field }) => <Switch label={t("common.status.active")} labelSide="right" checked={field.value} onCheckedChange={field.onChange} />} />
      </FormGrid>
    </Drawer>
  );
}
