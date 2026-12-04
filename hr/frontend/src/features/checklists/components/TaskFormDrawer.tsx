// Wide task form drawer (frames 86 / 91): name + type, assignee select + person search, due date, rich-text description.
// Run tasks take an absolute date; template tasks take a relative rule ("1 day before join date").
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { t, useT } from "@/i18n";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Drawer } from "@/components/ui/drawer";
import { Field, Label } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { RichTextEditor } from "@/components/shared/rich-text-editor";
import { EmployeePicker } from "./EmployeePicker";
import { ASSIGNEE_MODES, TASK_TYPES, assigneeModeLabel, taskTypeLabel, type DueAnchor, type TemplateKind } from "../data/types";

const schema = z
  .object({
    name: z.string().trim().min(1, t("common.validation.required")),
    type: z.enum(["CHECKLIST", "UPLOAD", "EMPLOYEE_INFORMATION"]),
    assigneeMode: z.enum(["LINE_MANAGER", "HR_MANAGER", "EMPLOYEE", "SPECIFIC"]),
    assigneeId: z.string().nullable(),
    dueDate: z.string().nullable(),
    dueOffsetDays: z.number().int().min(0, t("checklists.taskForm.validation.daysMin")).max(365, t("checklists.taskForm.validation.daysMax")),
    dueAnchor: z.enum(["BEFORE", "ON", "AFTER"]),
    description: z.string(),
  })
  .refine((v) => v.assigneeMode !== "SPECIFIC" || Boolean(v.assigneeId), { path: ["assigneeId"], message: t("checklists.taskForm.validation.selectEmployee") });

export type TaskFormValues = z.infer<typeof schema>;

export interface TaskFormDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** run = absolute due date · template = relative due rule */
  mode: "run" | "template";
  kind: TemplateKind;
  /** Existing values when editing; omit to create. */
  initial?: Partial<TaskFormValues> | null;
  saving?: boolean;
  onSubmit: (values: TaskFormValues) => void;
}

const DEFAULTS: TaskFormValues = {
  name: "",
  type: "CHECKLIST",
  assigneeMode: "SPECIFIC",
  assigneeId: null,
  dueDate: null,
  dueOffsetDays: 1,
  dueAnchor: "BEFORE",
  description: "",
};

const ANCHORS: readonly DueAnchor[] = ["BEFORE", "ON", "AFTER"];

export function TaskFormDrawer({ open, onOpenChange, mode, kind, initial, saving = false, onSubmit }: TaskFormDrawerProps) {
  const t = useT();
  const editing = Boolean(initial);
  const resolver = zodResolver(
    mode === "run" ? schema.refine((v) => Boolean(v.dueDate), { path: ["dueDate"], message: t("common.validation.required") }) : schema,
  );
  const {
    register,
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<TaskFormValues>({ resolver, defaultValues: DEFAULTS });

  useEffect(() => {
    if (open) reset({ ...DEFAULTS, ...initial });
  }, [open, initial, reset]);

  const assigneeMode = watch("assigneeMode");
  const anchorOptions: { value: DueAnchor; label: string }[] = ANCHORS.map((value) => ({ value, label: t(`checklists.taskForm.anchor.${value}.${kind}`) }));

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      size="lg"
      title={editing ? t("checklists.taskForm.titleEdit") : t("checklists.taskForm.titleNew")}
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
      <div className="grid grid-cols-1 gap-x-6 gap-y-7 sm:grid-cols-3">
        <Field label={t("checklists.taskForm.name")} required error={errors.name?.message} className="sm:col-span-2">
          <Input placeholder={t("checklists.taskForm.namePlaceholder")} {...register("name")} />
        </Field>
        <Field label={t("checklists.taskForm.type")} required error={errors.type?.message}>
          <Controller
            control={control}
            name="type"
            render={({ field }) => (
              <Select options={TASK_TYPES.map((value) => ({ value, label: taskTypeLabel(value) }))} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />
            )}
          />
        </Field>

        <div className="flex flex-col gap-2.5 sm:col-span-3">
          <Label required>{t("checklists.common.assignee")}</Label>
          <div className="grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-2">
            <Field error={errors.assigneeMode?.message}>
              <Controller
                control={control}
                name="assigneeMode"
                render={({ field }) => (
                  <Select
                    aria-label={t("checklists.taskForm.assigneeTypeAria")}
                    options={ASSIGNEE_MODES.map((value) => ({ value, label: assigneeModeLabel(value) }))}
                    value={field.value}
                    onValueChange={field.onChange}
                    onBlur={field.onBlur}
                  />
                )}
              />
            </Field>
            {assigneeMode === "SPECIFIC" ? (
              <Field error={errors.assigneeId?.message}>
                <Controller
                  control={control}
                  name="assigneeId"
                  render={({ field }) => <EmployeePicker value={field.value} onChange={field.onChange} onBlur={field.onBlur} placeholder={t("checklists.taskForm.searchEmployee")} />}
                />
              </Field>
            ) : (
              <p className="self-center text-sm font-medium text-ink-3">{t("checklists.taskForm.assigneeHint")}</p>
            )}
          </div>
        </div>

        {mode === "run" ? (
          <Field label={t("checklists.common.dueDate")} required error={errors.dueDate?.message} className="sm:col-span-3">
            <Controller control={control} name="dueDate" render={({ field }) => <DatePicker value={field.value} onChange={field.onChange} onBlur={field.onBlur} />} />
          </Field>
        ) : (
          <div className="flex flex-col gap-2.5 sm:col-span-3">
            <Label required>{t("checklists.common.dueDate")}</Label>
            <div className="grid grid-cols-[140px_1fr] gap-x-6">
              <Field error={errors.dueOffsetDays?.message}>
                <Input type="number" min={0} max={365} aria-label={t("checklists.taskForm.daysAria")} {...register("dueOffsetDays", { valueAsNumber: true })} />
              </Field>
              <Field>
                <Controller
                  control={control}
                  name="dueAnchor"
                  render={({ field }) => <Select aria-label={t("checklists.taskForm.anchorAria")} options={anchorOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />}
                />
              </Field>
            </div>
          </div>
        )}

        <Field label={t("common.label.description")} error={errors.description?.message} className="sm:col-span-3">
          <Controller
            control={control}
            name="description"
            render={({ field }) => <RichTextEditor value={field.value} onChange={field.onChange} onBlur={field.onBlur} placeholder={t("checklists.taskForm.descriptionPlaceholder")} minHeight={120} />}
          />
        </Field>
      </div>
    </Drawer>
  );
}
