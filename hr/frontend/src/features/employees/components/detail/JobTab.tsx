// Job tab (frame 25): Employment Information, Job Timeline, Contract Timeline, Work Schedule.
import { useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { differenceInMonths, parseISO } from "date-fns";
import { EMPLOYMENT_TYPES, type EmploymentType } from "@/data/people";
import { employeeById, namesOf, useDirectory } from "@/lib/directory";
import { formatDate } from "@/lib/format";
import { t, tEnum, useT } from "@/i18n";
import { Button, DatePicker, Field, Input, Modal, Select, toOptions } from "@/components/ui";
import { DataTable, FormGrid, isLocked, KeyValueGrid, type DataTableColumn } from "@/components/shared";
import { HttpError } from "@/lib/http";
import { useAddContract, useAddJobTimelineEntry, useUpdateEmployee } from "../../api/hooks";
import { handleOf } from "../../data/handle";
import type { ContractEntry, EmployeeRecord, JobTimelineEntry } from "../../data/types";
import { SectionCard } from "./SectionCard";

const REQUIRED = t("common.validation.required");

const serviceYears = (joinDate: string) => {
  const months = Math.max(0, differenceInMonths(new Date(), parseISO(joinDate)));
  const years = Math.floor(months / 12);
  const rest = months % 12;
  return t("employees.job.serviceYearValue", { years, months: rest });
};

const employmentTypeOptions = () => EMPLOYMENT_TYPES.map((value) => ({ value, label: tEnum("common.employmentType", value) }));

const JOB_COLUMNS: DataTableColumn<JobTimelineEntry>[] = [
  { id: "date", header: t("employees.job.effectiveDate"), accessor: "effectiveDate", sortable: false, cell: (r) => formatDate(r.effectiveDate) },
  { id: "title", header: t("common.label.jobTitle"), accessor: "jobTitle", sortable: false },
  { id: "position", header: t("employees.job.positionType"), accessor: (r) => r.positionType || null, sortable: false },
  { id: "type", header: t("employees.job.employmentType"), accessor: "employmentType", sortable: false, cell: (r) => tEnum("common.employmentType", r.employmentType) },
  { id: "manager", header: t("common.label.lineManager"), accessor: (r) => r.lineManager || null, sortable: false },
];

const CONTRACT_COLUMNS: DataTableColumn<ContractEntry>[] = [
  { id: "number", header: t("employees.job.contractNumber"), accessor: "number", sortable: false },
  { id: "name", header: t("employees.job.contractName"), accessor: "name", sortable: false },
  { id: "type", header: t("employees.job.contractType"), accessor: "type", sortable: false },
  { id: "start", header: t("common.label.startDate"), accessor: "startDate", sortable: false, cell: (r) => formatDate(r.startDate) },
  { id: "end", header: t("common.label.endDate"), accessor: (r) => r.endDate, sortable: false, cell: (r) => (r.endDate ? formatDate(r.endDate) : "-") },
];

const footerFor = (close: () => void, pending: boolean, label = t("common.action.save")) => (
  <>
    <Button variant="secondary" onClick={close} disabled={pending}>{t("common.action.cancel")}</Button>
    <Button type="submit" loading={pending}>{label}</Button>
  </>
);

const employmentSchema = z.object({ joinDate: z.string().min(1, REQUIRED), employmentType: z.enum(["Fulltime", "Parttime", "Contractor"]) });
type EmploymentValues = z.infer<typeof employmentSchema>;

function EmploymentModal({ employee, open, onOpenChange }: { employee: EmployeeRecord; open: boolean; onOpenChange: (o: boolean) => void }) {
  const update = useUpdateEmployee();
  const defaults = (): EmploymentValues => ({ joinDate: employee.joinDate, employmentType: employee.employmentType });
  const { control, handleSubmit, reset, formState: { errors } } = useForm<EmploymentValues>({ resolver: zodResolver(employmentSchema), defaultValues: defaults() });
  useEffect(() => { if (open) reset(defaults()); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const submit = handleSubmit((values) =>
    update.mutate({ id: employee.id, patch: values }, { onSuccess: () => { toast.success(t("employees.job.employmentUpdated")); onOpenChange(false); }, onError: () => toast.error(t("employees.job.employmentError")) }),
  );
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={t("employees.job.editEmploymentInfo")} onSubmit={submit} footer={footerFor(() => onOpenChange(false), update.isPending)}>
      <FormGrid>
        <Field label={t("employees.job.employeeId")}><Input readOnly value={employee.employeeNo} /></Field>
        <Field label={t("employees.job.joinDate")} required error={errors.joinDate?.message}>
          <Controller control={control} name="joinDate" render={({ field }) => <DatePicker value={field.value} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />} />
        </Field>
        <Field label={t("employees.job.employmentType")} required error={errors.employmentType?.message}>
          <Controller control={control} name="employmentType" render={({ field }) => <Select options={employmentTypeOptions()} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />} />
        </Field>
      </FormGrid>
    </Modal>
  );
}

const jobSchema = z.object({
  effectiveDate: z.string().min(1, REQUIRED),
  jobTitle: z.string().min(1, REQUIRED),
  positionType: z.string().trim(),
  employmentType: z.enum(["Fulltime", "Parttime", "Contractor"]),
  managerId: z.string(),
});
type JobValues = z.infer<typeof jobSchema>;

function JobEntryModal({ employee, open, onOpenChange }: { employee: EmployeeRecord; open: boolean; onOpenChange: (o: boolean) => void }) {
  const add = useAddJobTimelineEntry();
  const directory = useDirectory();
  const defaults = (): JobValues => ({ effectiveDate: "", jobTitle: employee.jobTitle, positionType: "", employmentType: employee.employmentType, managerId: employee.managerId ?? "" });
  const { register, control, handleSubmit, reset, formState: { errors } } = useForm<JobValues>({ resolver: zodResolver(jobSchema), defaultValues: defaults() });
  useEffect(() => { if (open) reset(defaults()); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const submit = handleSubmit((values) => {
    const manager = employeeById(values.managerId);
    add.mutate(
      { id: employee.id, entry: { effectiveDate: values.effectiveDate, jobTitle: values.jobTitle, positionType: values.positionType, employmentType: values.employmentType as EmploymentType, lineManager: manager ? handleOf(manager.name) : "" } },
      { onSuccess: () => { toast.success(t("employees.job.entryAdded")); onOpenChange(false); }, onError: (error) => toast.error(error instanceof HttpError && error.code === "odoo.owned" ? error.message : t("employees.job.entryError")) },
    );
  });
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={t("employees.job.addJobTimeline")} size="lg" onSubmit={submit} footer={footerFor(() => onOpenChange(false), add.isPending, t("common.action.add"))}>
      <FormGrid columns={2}>
        <Field label={t("employees.job.effectiveDate")} required error={errors.effectiveDate?.message}>
          <Controller control={control} name="effectiveDate" render={({ field }) => <DatePicker value={field.value} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />} />
        </Field>
        <Field label={t("common.label.jobTitle")} required error={errors.jobTitle?.message} hint={isLocked(employee, "jobTitle") ? t("common.source.lockedHint") : undefined}>
          <Controller control={control} name="jobTitle" render={({ field }) => <Select disabled={isLocked(employee, "jobTitle")} options={toOptions(namesOf(directory.jobTitles))} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("employees.drawer.selectJobTitle")} />} />
        </Field>
        <Field label={t("employees.job.positionType")}><Input placeholder={t("employees.general.inputHere")} {...register("positionType")} /></Field>
        <Field label={t("employees.job.employmentType")} required>
          <Controller control={control} name="employmentType" render={({ field }) => <Select options={employmentTypeOptions()} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />} />
        </Field>
        <Field label={t("common.label.lineManager")} className="col-span-full" hint={isLocked(employee, "managerId") ? t("common.source.lockedHint") : undefined}>
          <Controller control={control} name="managerId" render={({ field }) => (
            <Select disabled={isLocked(employee, "managerId")} options={[{ value: "", label: t("employees.drawer.noLineManager") }, ...directory.employees.filter((e) => e.id !== employee.id).map((e) => ({ value: e.id, label: e.name }))]} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />
          )} />
        </Field>
      </FormGrid>
    </Modal>
  );
}

const contractSchema = z.object({
  number: z.string().trim().min(1, REQUIRED),
  name: z.string().trim().min(1, REQUIRED),
  type: z.string().trim().min(1, REQUIRED),
  startDate: z.string().min(1, REQUIRED),
  endDate: z.string(),
});
type ContractValues = z.infer<typeof contractSchema>;

function ContractModal({ employee, open, onOpenChange }: { employee: EmployeeRecord; open: boolean; onOpenChange: (o: boolean) => void }) {
  const add = useAddContract();
  const { register, control, handleSubmit, reset, formState: { errors } } = useForm<ContractValues>({ resolver: zodResolver(contractSchema), defaultValues: { number: "", name: "", type: "", startDate: "", endDate: "" } });
  useEffect(() => { if (open) reset({ number: "", name: "", type: "", startDate: "", endDate: "" }); }, [open, reset]);
  const submit = handleSubmit((values) =>
    add.mutate({ id: employee.id, entry: { ...values, endDate: values.endDate || null } }, { onSuccess: () => { toast.success(t("employees.job.contractAdded")); onOpenChange(false); }, onError: () => toast.error(t("employees.job.contractError")) }),
  );
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={t("employees.job.addContract")} size="lg" onSubmit={submit} footer={footerFor(() => onOpenChange(false), add.isPending, t("common.action.add"))}>
      <FormGrid columns={2}>
        <Field label={t("employees.job.contractNumber")} required error={errors.number?.message}><Input placeholder="#12345" {...register("number")} /></Field>
        <Field label={t("employees.job.contractName")} required error={errors.name?.message}><Input placeholder={t("employees.job.contractNamePlaceholder")} {...register("name")} /></Field>
        <Field label={t("employees.job.contractType")} required error={errors.type?.message} className="col-span-full"><Input placeholder={t("employees.job.contractTypePlaceholder")} {...register("type")} /></Field>
        <Field label={t("common.label.startDate")} required error={errors.startDate?.message}>
          <Controller control={control} name="startDate" render={({ field }) => <DatePicker value={field.value} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />} />
        </Field>
        <Field label={t("common.label.endDate")}>
          <Controller control={control} name="endDate" render={({ field }) => <DatePicker value={field.value || null} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />} />
        </Field>
      </FormGrid>
    </Modal>
  );
}

function ScheduleModal({ employee, open, onOpenChange }: { employee: EmployeeRecord; open: boolean; onOpenChange: (o: boolean) => void }) {
  const update = useUpdateEmployee();
  const schedules = useDirectory().schedules.map((s) => ({ name: s.name, days: s.daysLabel, hoursPerWeek: s.hoursPerWeek }));
  const [name, setName] = useState(employee.workSchedule.name);
  useEffect(() => { if (open) setName(employee.workSchedule.name); }, [open, employee.workSchedule.name]);
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const schedule = schedules.find((s) => s.name === name);
    if (!schedule) return;
    update.mutate({ id: employee.id, patch: { workSchedule: schedule } }, { onSuccess: () => { toast.success(t("employees.job.scheduleUpdated")); onOpenChange(false); }, onError: () => toast.error(t("employees.job.scheduleError")) });
  };
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={t("employees.job.editWorkSchedule")} onSubmit={submit} footer={footerFor(() => onOpenChange(false), update.isPending)}>
      <Field label={t("employees.job.workSchedule")} required>
        <Select options={schedules.map((s) => ({ value: s.name, label: s.name, description: t("employees.job.scheduleDescription", { days: s.days, hours: s.hoursPerWeek }) }))} value={name} onValueChange={setName} />
      </Field>
    </Modal>
  );
}

export function JobTab({ employee }: { employee: EmployeeRecord }) {
  const t = useT();
  const [modal, setModal] = useState<"employment" | "job" | "contract" | "schedule" | null>(null);
  const close = () => setModal(null);
  return (
    <>
      <SectionCard title={t("employees.job.employmentInfo")} action="edit" onAction={() => setModal("employment")}>
        <KeyValueGrid columns={1} items={[{ label: t("employees.job.employeeId"), value: employee.employeeNo }, { label: t("employees.job.serviceYear"), value: serviceYears(employee.joinDate) }, { label: t("employees.job.joinDate"), value: formatDate(employee.joinDate) }]} />
      </SectionCard>
      <SectionCard title={t("employees.job.jobTimeline")} action="add" onAction={() => setModal("job")} divider={false}>
        <DataTable aria-label={t("employees.job.jobTimeline")} columns={JOB_COLUMNS} data={employee.jobTimeline} footer="none" density="sm" minWidth={560}
          empty={<p className="py-2 text-center text-sm font-medium text-ink-3">{t("employees.job.noJobHistory")}</p>} />
      </SectionCard>
      <SectionCard title={t("employees.job.contractTimeline")} action="add" onAction={() => setModal("contract")} divider={false}>
        <DataTable aria-label={t("employees.job.contractTimeline")} columns={CONTRACT_COLUMNS} data={employee.contracts} footer="none" density="sm" minWidth={560}
          empty={<p className="py-2 text-center text-sm font-medium text-ink-3">{t("employees.job.noContracts")}</p>} />
      </SectionCard>
      <SectionCard title={t("employees.job.workSchedule")} action="edit" onAction={() => setModal("schedule")}>
        <KeyValueGrid columns={1} items={[{ label: t("employees.job.schedule"), value: employee.workSchedule.name }, { label: t("employees.job.workingDays"), value: employee.workSchedule.days }, { label: t("employees.job.hoursPerWeek"), value: t("employees.job.hoursValue", { hours: employee.workSchedule.hoursPerWeek }) }]} />
      </SectionCard>

      <EmploymentModal employee={employee} open={modal === "employment"} onOpenChange={(o) => !o && close()} />
      <JobEntryModal employee={employee} open={modal === "job"} onOpenChange={(o) => !o && close()} />
      <ContractModal employee={employee} open={modal === "contract"} onOpenChange={(o) => !o && close()} />
      <ScheduleModal employee={employee} open={modal === "schedule"} onOpenChange={(o) => !o && close()} />
    </>
  );
}
