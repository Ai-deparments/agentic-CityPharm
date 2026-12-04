// Narrow "New Template" / "Edit Template" drawer (frame 89). The reference labels the first field "Task Name"; corrected to "Template Name".
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { t, useT } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";

const schema = z.object({
  name: z.string().trim().min(1, t("common.validation.required")).max(80, t("common.validation.maxLength", { max: 80 })),
  description: z.string().trim().max(160, t("common.validation.maxLength", { max: 160 })),
  isDefault: z.boolean(),
});

export type TemplateFormValues = z.infer<typeof schema>;

export interface TemplateFormDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initial?: TemplateFormValues | null;
  saving?: boolean;
  onSubmit: (values: TemplateFormValues) => void;
}

export function TemplateFormDrawer({ open, onOpenChange, initial, saving = false, onSubmit }: TemplateFormDrawerProps) {
  const t = useT();
  const editing = Boolean(initial);
  const {
    register,
    handleSubmit,
    reset,
    control,
    formState: { errors },
  } = useForm<TemplateFormValues>({ resolver: zodResolver(schema), defaultValues: { name: "", description: "", isDefault: false } });

  useEffect(() => {
    if (open) reset(initial ?? { name: "", description: "", isDefault: false });
  }, [open, initial, reset]);

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? t("checklists.templateForm.titleEdit") : t("checklists.templateForm.titleNew")}
      onSubmit={handleSubmit(onSubmit)}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={saving}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={saving}>
            {editing ? t("common.action.save") : t("common.action.create")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-7">
        <Field label={t("checklists.templateForm.name")} required error={errors.name?.message}>
          <Input placeholder={t("checklists.templateForm.namePlaceholder")} {...register("name")} />
        </Field>
        <Field label={t("common.label.description")} error={errors.description?.message}>
          <Input placeholder={t("checklists.templateForm.descriptionPlaceholder")} {...register("description")} />
        </Field>
        <div className="flex flex-col gap-2">
          <Controller
            control={control}
            name="isDefault"
            render={({ field }) => <Checkbox size="md" checked={field.value} onCheckedChange={field.onChange} label={t("checklists.templateForm.isDefault")} />}
          />
          <p className="text-xs font-medium text-ink-3">{t("checklists.templateForm.isDefaultHint")}</p>
        </div>
      </div>
    </Drawer>
  );
}
