// Narrow drawer behind the blue pencil on an employee row (frames 84 / 87). No reference exists for its content:
// it edits the run's key date, office and status.
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { employeeById } from "@/data/people";
import { namesOf, useDirectory } from "@/lib/directory";
import { t, useT } from "@/i18n";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Select, toOptions } from "@/components/ui/select";
import { PersonCell } from "@/components/shared/person-cell";
import { RUN_STATUSES, runStatusLabel, type RunSummary, type TemplateKind } from "../data/types";

const schema = z.object({
  keyDate: z.string().min(1, t("common.validation.required")),
  office: z.string().min(1, t("common.validation.required")),
  status: z.enum(["NOT_STARTED", "IN_PROGRESS", "COMPLETED"]),
});

export type RunFormValues = z.infer<typeof schema>;

export interface RunEditDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  run: RunSummary | null;
  kind: TemplateKind;
  saving?: boolean;
  onSubmit: (values: RunFormValues) => void;
}

export function RunEditDrawer({ open, onOpenChange, run, kind, saving = false, onSubmit }: RunEditDrawerProps) {
  const directory = useDirectory();
  const OFFICES = namesOf(directory.offices);
  const t = useT();
  const employee = employeeById(run?.employeeId);
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<RunFormValues>({ resolver: zodResolver(schema), defaultValues: { keyDate: "", office: "", status: "IN_PROGRESS" } });

  useEffect(() => {
    if (open && run) reset({ keyDate: run.keyDate, office: run.office, status: run.status });
  }, [open, run, reset]);

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={t(`checklists.runEdit.title.${kind}`)}
      onSubmit={handleSubmit(onSubmit)}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={saving}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={saving}>
            {t("common.action.save")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-7">
        {employee ? (
          <div className="flex flex-col gap-2.5">
            <p className="text-sm font-medium text-ink">{t("common.label.employee")}</p>
            <PersonCell name={employee.name} secondary={employee.jobTitle} avatar={<Avatar name={employee.name} tint={employee.avatarTint} size="md" />} />
          </div>
        ) : null}
        <Field label={kind === "onboarding" ? t("checklists.common.joinDate") : kind === "probation" ? t("checklists.start.keyDate.probation") : t("checklists.common.lastWorkingDate")} required error={errors.keyDate?.message}>
          <Controller control={control} name="keyDate" render={({ field }) => <DatePicker value={field.value} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />} />
        </Field>
        <Field label={t("common.label.office")} required error={errors.office?.message}>
          <Controller
            control={control}
            name="office"
            render={({ field }) => (
              <Select options={toOptions(OFFICES)} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("checklists.runEdit.selectOffice")} />
            )}
          />
        </Field>
        <Field label={t("common.label.status")} required error={errors.status?.message}>
          <Controller
            control={control}
            name="status"
            render={({ field }) => (
              <Select options={RUN_STATUSES.map((value) => ({ value, label: runStatusLabel(value) }))} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />
            )}
          />
        </Field>
      </div>
    </Drawer>
  );
}
