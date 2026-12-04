// "Add New Profile" drawer (frames 21–22) and its edit variant. react-hook-form + zod, inline errors.
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";

import { namesOf, useDirectory } from "@/lib/directory";
import { t, useT } from "@/i18n";
import { Button, DatePicker, Drawer, Field, Input, Select, toOptions } from "@/components/ui";
import { HttpError } from "@/lib/http";
import { FormGrid, isLocked, SourceBadge } from "@/components/shared";
import { useCreateEmployee, useUpdateEmployee } from "../api/hooks";
import type { EmployeeRecord } from "../data/types";

const schema = z.object({
  firstName: z.string().trim().min(1, t("common.validation.required")),
  lastName: z.string().trim().min(1, t("common.validation.required")),
  // many employees have no work e-mail: optional, checked only when typed (owner 20.11)
  email: z.string().trim().refine((v) => v === "" || z.string().email().safeParse(v).success, t("common.validation.email")),
  phone: z.string().trim(),
  joinDate: z.string().min(1, t("common.validation.required")),
  jobTitle: z.string(),
  department: z.string(),
  office: z.string(),
  managerId: z.string(),
});

type FormValues = z.infer<typeof schema>;

const splitName = (name: string) => {
  const [first = "", ...rest] = name.trim().split(/\s+/);
  return { firstName: first, lastName: rest.join(" ") };
};

const valuesOf = (employee: EmployeeRecord | null): FormValues => ({
  ...splitName(employee?.name ?? ""),
  email: employee?.email ?? "",
  phone: "",
  joinDate: employee?.joinDate ?? "",
  jobTitle: employee?.jobTitle ?? "",
  department: employee?.department ?? "",
  office: employee?.office ?? "",
  managerId: employee?.managerId ?? "",
});

export interface EmployeeFormDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** When set the drawer edits this employee; otherwise it creates a new profile. */
  employee?: EmployeeRecord | null;
}

export function EmployeeFormDrawer({ open, onOpenChange, employee = null }: EmployeeFormDrawerProps) {
  const directory = useDirectory();
  const DEPARTMENTS = namesOf(directory.departments);
  const EMPLOYEES = directory.employees;
  const JOB_TITLES = namesOf(directory.jobTitles);
  const OFFICES = namesOf(directory.offices);
  const t = useT();
  const editing = Boolean(employee);
  const create = useCreateEmployee();
  const update = useUpdateEmployee();
  const pending = create.isPending || update.isPending;

  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: valuesOf(employee) });

  useEffect(() => {
    if (open) reset(valuesOf(employee));
  }, [open, employee, reset]);

  const close = () => onOpenChange(false);
  // a field Odoo owns on this person is shown closed and never sent (02.12: changed in Odoo, the sync brings it here)
  const locked = (key: string) => isLocked(employee, key);
  const hint = (key: string) => (locked(key) ? t("common.source.lockedHint") : undefined);

  const submit = handleSubmit((values) => {
    if (employee) {
      update.mutate(
        {
          id: employee.id,
          patch: {
            ...(locked("firstName") || locked("lastName") ? {} : { name: `${values.firstName} ${values.lastName}`.trim() }),
            ...(locked("email") ? {} : { email: values.email }),
            ...(locked("joinDate") ? {} : { joinDate: values.joinDate }),
            ...(locked("jobTitle") ? {} : { jobTitle: values.jobTitle }),
            ...(locked("department") ? {} : { department: values.department }),
            ...(locked("office") ? {} : { office: values.office }),
            ...(locked("managerId") ? {} : { managerId: values.managerId || null }),
          },
        },
        {
          onSuccess: () => {
            toast.success(t("employees.toast.updated"));
            close();
          },
          onError: (error) => toast.error(error instanceof HttpError && error.code === "odoo.owned" ? error.message : t("employees.toast.updateError")),
        },
      );
      return;
    }
    create.mutate(
      {
        firstName: values.firstName,
        lastName: values.lastName,
        email: values.email,
        joinDate: values.joinDate,
        phone: values.phone,
        jobTitle: values.jobTitle,
        department: values.department,
        office: values.office,
        managerId: values.managerId || null,
      },
      {
        onSuccess: (created) => {
          toast.success(t("employees.toast.created", { name: created.name }));
          close();
        },
        onError: () => toast.error(t("employees.toast.createError")),
      },
    );
  });

  const managerOptions = [{ value: "", label: t("employees.drawer.noLineManager") }, ...EMPLOYEES.filter((e) => e.id !== employee?.id).map((e) => ({ value: e.id, label: e.name }))];

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? t("employees.drawer.editTitle") : t("employees.drawer.addTitle")}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={close} disabled={pending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={pending}>
            {editing ? t("common.action.save") : t("common.action.create")}
          </Button>
        </>
      }
    >
      {employee ? (
        <div className="mb-4 flex items-center gap-2 text-sm text-ink-3">
          <SourceBadge mark={employee} />
          <span>{employee.source === "odoo" ? (employee.odooArchived ? t("common.source.archivedTip") : t("common.source.odooTip")) : t("common.source.manualTip")}</span>
        </div>
      ) : null}
      <FormGrid>
        <Field label={t("employees.drawer.firstName")} required error={errors.firstName?.message} hint={hint("firstName")}>
          <Input placeholder={t("employees.drawer.firstNamePlaceholder")} autoComplete="given-name" readOnly={locked("firstName")} {...register("firstName")} />
        </Field>
        <Field label={t("employees.drawer.lastName")} required={!locked("lastName")} error={errors.lastName?.message} hint={hint("lastName")}>
          <Input placeholder={t("employees.drawer.lastNamePlaceholder")} autoComplete="family-name" readOnly={locked("lastName")} {...register("lastName")} />
        </Field>
        <Field label={t("common.label.email")} error={errors.email?.message} hint={hint("email")}>
          <Input type="email" placeholder={t("employees.drawer.emailPlaceholder")} autoComplete="email" readOnly={locked("email")} {...register("email")} />
        </Field>
        <Field label={t("employees.drawer.joinDate")} required error={errors.joinDate?.message} hint={hint("joinDate")}>
          <Controller control={control} name="joinDate" render={({ field }) => <DatePicker value={field.value} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} disabled={locked("joinDate")} />} />
        </Field>
        {editing ? null : (
          <Field label={t("common.label.phone")}>
            <Input type="tel" placeholder="+998 90 123 45 67" autoComplete="tel" {...register("phone")} />
          </Field>
        )}
        <>
            <Field label={t("common.label.jobTitle")} hint={hint("jobTitle")}>
              <Controller
                control={control}
                name="jobTitle"
                render={({ field }) => <Select disabled={locked("jobTitle")} options={toOptions(JOB_TITLES)} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("employees.drawer.selectJobTitle")} />}
              />
            </Field>
            <Field label={t("common.label.department")} hint={hint("department")}>
              <Controller
                control={control}
                name="department"
                render={({ field }) => <Select disabled={locked("department")} options={toOptions(DEPARTMENTS)} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("employees.drawer.selectDepartment")} />}
              />
            </Field>
            <Field label={t("common.label.office")} hint={hint("office")}>
              <Controller
                control={control}
                name="office"
                render={({ field }) => <Select disabled={locked("office")} options={toOptions(OFFICES)} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("employees.drawer.selectOffice")} />}
              />
            </Field>
            <Field label={t("common.label.lineManager")} hint={hint("managerId")}>
              <Controller control={control} name="managerId" render={({ field }) => <Select disabled={locked("managerId")} options={managerOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />} />
            </Field>
          </>
      </FormGrid>
    </Drawer>
  );
}
