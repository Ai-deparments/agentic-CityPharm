import { useEffect, useMemo } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { FormGrid } from "@/components/shared/page";
import { RichTextEditor } from "@/components/shared/rich-text-editor";
import { t, useT } from "@/i18n";
import { useCreateTemplate, useStages, useUpdateTemplate } from "../api/hooks";
import type { EmailTemplate } from "../data/types";

const schema = z.object({
  name: z.string().trim().min(2, t("recruitment.templateForm.validation.name")),
  stageId: z.string().min(1, t("recruitment.templateForm.validation.stage")),
  subject: z.string().trim().min(2, t("recruitment.templateForm.validation.subject")),
  body: z.string().min(1, t("recruitment.templateForm.validation.body")),
});
type Values = z.infer<typeof schema>;

export interface EmailTemplateDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  template: EmailTemplate | null;
}

/** "Detail Email Template" (frame 76): Stage + Email Template read-only on system templates, editable Subject and body. */
export function EmailTemplateDrawer({ open, onOpenChange, template }: EmailTemplateDrawerProps) {
  const t = useT();
  const stages = useStages();
  const create = useCreateTemplate();
  const update = useUpdateTemplate();
  const pending = create.isPending || update.isPending;
  const locked = Boolean(template?.locked);
  const defaults = useMemo<Values>(
    () => ({ name: template?.name ?? "", stageId: template?.stageId ?? "", subject: template?.subject ?? "", body: template?.body ?? "" }),
    [template],
  );
  const { register, control, handleSubmit, reset, formState } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: defaults, mode: "onTouched" });
  useEffect(() => {
    if (open) reset(defaults);
  }, [open, defaults, reset]);

  const submit = handleSubmit((values) => {
    if (template) {
      update.mutate(
        { id: template.id, patch: locked ? { subject: values.subject, body: values.body } : values },
        { onSuccess: () => { onOpenChange(false); toast.success(t("recruitment.templateForm.saved")); }, onError: () => toast.error(t("recruitment.templateForm.saveError")) },
      );
    } else {
      create.mutate(values, {
        onSuccess: () => { onOpenChange(false); toast.success(t("recruitment.templateForm.created")); },
        onError: () => toast.error(t("recruitment.templateForm.saveError")),
      });
    }
  });

  const stageOptions = (stages.data ?? []).map((s) => ({ value: s.id, label: s.name }));

  return (
    <Drawer
      open={open}
      onOpenChange={(next) => !pending && onOpenChange(next)}
      size="lg"
      title={template ? t("recruitment.templateForm.detailTitle") : t("recruitment.templateForm.newTitle")}
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={pending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={pending}>
            {t("common.action.save")}
          </Button>
        </>
      }
    >
      <FormGrid columns={2}>
        <Field label={t("recruitment.templateForm.stage")} required={!locked} error={formState.errors.stageId?.message} hint={locked ? t("recruitment.templateForm.lockedHint") : undefined}>
          <Controller
            control={control}
            name="stageId"
            render={({ field }) => (
              <Select options={stageOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("recruitment.templateForm.selectStage")} disabled={locked} variant={locked ? "filled" : "outline"} />
            )}
          />
        </Field>
        <Field label={t("recruitment.templateForm.name")} required={!locked} error={formState.errors.name?.message} hint={locked ? t("recruitment.templateForm.lockedHint") : undefined}>
          <Input placeholder={t("recruitment.templateForm.namePlaceholder")} readOnly={locked} variant={locked ? "filled" : "outline"} {...register("name")} />
        </Field>
        <Field label={t("recruitment.templateForm.subject")} required error={formState.errors.subject?.message} className="col-span-full" hint={t("recruitment.templateForm.variables")}>
          <Input placeholder={t("recruitment.templateForm.subjectPlaceholder")} {...register("subject")} />
        </Field>
        <Field label={t("recruitment.templateForm.body")} required error={formState.errors.body?.message} className="col-span-full">
          <Controller control={control} name="body" render={({ field }) => <RichTextEditor value={field.value} onChange={field.onChange} onBlur={field.onBlur} placeholder={t("recruitment.templateForm.bodyPlaceholder")} minHeight={420} className="[&_p+p]:mt-4!" />} />
        </Field>
      </FormGrid>
    </Drawer>
  );
}
