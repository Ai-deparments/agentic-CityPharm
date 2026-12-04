// General tab (frames 23–24): Personal Info (read / inline edit), Address, Emergency Contact.
import { useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { formatDate } from "@/lib/format";
import { t, tEnum, useT } from "@/i18n";
import { Button, DatePicker, Field, Input, Modal, Select, toOptions } from "@/components/ui";
import { FormGrid, isLocked, KeyValueGrid } from "@/components/shared";
import { HttpError } from "@/lib/http";
import { useUpdateEmployee } from "../../api/hooks";
import { MARITAL_STATUS_OPTIONS, NATIONALITIES, type EmployeeRecord, type MaritalStatus } from "../../data/types";
import { SectionCard } from "./SectionCard";

const REQUIRED = t("common.validation.required");
const GENDER_OPTIONS = [
  { value: "Female", label: t("common.gender.female") },
  { value: "Male", label: t("common.gender.male") },
] as const;
const genderLabel = (value: string) => tEnum("common.gender", value.toLowerCase(), value);

const personalSchema = z.object({
  legalName: z.string().trim().min(1, REQUIRED),
  gender: z.enum(["Female", "Male"], { message: REQUIRED }),
  birthDate: z.string().min(1, REQUIRED),
  email: z.string().trim().min(1, REQUIRED).email(t("common.validation.email")),
  nationality: z.string().min(1, REQUIRED),
  phone: z.string().trim().min(1, REQUIRED),
  healthInsurance: z.string().trim(),
  maritalStatus: z.string(),
  personalTaxId: z.string().trim(),
  socialInsurance: z.string().trim(),
});
type PersonalValues = z.infer<typeof personalSchema>;

const personalValues = (e: EmployeeRecord): PersonalValues => ({
  legalName: e.legalName,
  gender: e.gender,
  birthDate: e.birthDate,
  email: e.email,
  nationality: e.nationality,
  phone: e.phone,
  healthInsurance: e.healthInsurance,
  maritalStatus: e.maritalStatus ?? "",
  personalTaxId: e.personalTaxId,
  socialInsurance: e.socialInsurance,
});

function PersonalInfoForm({ employee, onDone }: { employee: EmployeeRecord; onDone: () => void }) {
  const t = useT();
  const update = useUpdateEmployee();
  const {
    register,
    control,
    handleSubmit,
    formState: { errors },
  } = useForm<PersonalValues>({ resolver: zodResolver(personalSchema), defaultValues: personalValues(employee) });
  // what Odoo owns on this person is shown closed and never sent (02.12: changed in Odoo, the sync brings it here)
  const locked = (key: keyof PersonalValues) => isLocked(employee, key);
  const hint = (key: keyof PersonalValues) => (locked(key) ? t("common.source.lockedHint") : undefined);

  const submit = handleSubmit((values) => {
    const patch: Partial<EmployeeRecord> = { ...values, gender: values.gender as EmployeeRecord["gender"], maritalStatus: (values.maritalStatus || null) as MaritalStatus | null };
    for (const key of Object.keys(values) as (keyof PersonalValues)[]) if (locked(key)) delete patch[key];
    update.mutate(
      { id: employee.id, patch },
      {
        onSuccess: () => { toast.success(t("employees.general.personalUpdated")); onDone(); },
        onError: (error) => toast.error(error instanceof HttpError && error.code === "odoo.owned" ? error.message : t("employees.general.personalError")),
      },
    );
  });

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-7">
      <FormGrid columns={2}>
        <Field label={t("common.label.fullName")} required error={errors.legalName?.message} hint={hint("legalName")} className="col-span-full">
          <Input readOnly={locked("legalName")} {...register("legalName")} />
        </Field>
        <Field label={t("employees.general.gender")} required error={errors.gender?.message} hint={hint("gender")}>
          <Controller control={control} name="gender" render={({ field }) => <Select disabled={locked("gender")} options={GENDER_OPTIONS} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} />} />
        </Field>
        <Field label={t("employees.general.dateOfBirth")} required error={errors.birthDate?.message} hint={hint("birthDate")}>
          <Controller control={control} name="birthDate" render={({ field }) => <DatePicker disabled={locked("birthDate")} value={field.value} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />} />
        </Field>
        <Field label={t("common.label.email")} required error={errors.email?.message} hint={hint("email")}>
          <Input type="email" readOnly={locked("email")} {...register("email")} />
        </Field>
        <Field label={t("common.label.phone")} required error={errors.phone?.message} hint={hint("phone")}>
          <Input readOnly={locked("phone")} {...register("phone")} />
        </Field>
        <Field label={t("employees.general.nationality")} required error={errors.nationality?.message}>
          <Controller control={control} name="nationality" render={({ field }) => <Select options={toOptions(NATIONALITIES)} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("employees.general.selectNationality")} />} />
        </Field>
        <Field label={t("employees.general.healthInsurance")} error={errors.healthInsurance?.message}>
          <Input placeholder={t("employees.general.inputHere")} {...register("healthInsurance")} />
        </Field>
        <Field label={t("employees.general.maritalStatus")}>
          <Controller control={control} name="maritalStatus" render={({ field }) => <Select options={MARITAL_STATUS_OPTIONS} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("common.action.select")} />} />
        </Field>
        <Field label={t("employees.general.personalTaxId")}>
          <Input placeholder={t("employees.general.inputHere")} {...register("personalTaxId")} />
        </Field>
        <Field label={t("employees.general.socialInsurance")} className="col-span-full">
          <Input placeholder={t("employees.general.inputHere")} {...register("socialInsurance")} />
        </Field>
      </FormGrid>
      <div className="flex justify-end gap-4">
        <Button variant="secondary" size="md" onClick={onDone} disabled={update.isPending}>
          {t("common.action.cancel")}
        </Button>
        <Button type="submit" size="md" loading={update.isPending}>
          {t("common.action.saveChanges")}
        </Button>
      </div>
    </form>
  );
}

const addressSchema = z.object({
  primary: z.string().trim().min(1, REQUIRED),
  country: z.string().trim().min(1, REQUIRED),
  state: z.string().trim().min(1, REQUIRED),
  city: z.string().trim().min(1, REQUIRED),
  postCode: z.string().trim().min(1, REQUIRED),
});
type AddressValues = z.infer<typeof addressSchema>;

function AddressModal({ employee, open, onOpenChange }: { employee: EmployeeRecord; open: boolean; onOpenChange: (open: boolean) => void }) {
  const t = useT();
  const update = useUpdateEmployee();
  const { register, handleSubmit, reset, formState: { errors } } = useForm<AddressValues>({ resolver: zodResolver(addressSchema), defaultValues: employee.address });
  useEffect(() => { if (open) reset(employee.address); }, [open, employee.address, reset]);
  const submit = handleSubmit((values) =>
    update.mutate({ id: employee.id, patch: { address: values } }, { onSuccess: () => { toast.success(t("employees.general.addressUpdated")); onOpenChange(false); }, onError: () => toast.error(t("employees.general.addressError")) }),
  );
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={t("employees.general.editAddress")} size="lg" onSubmit={submit}
      footer={<><Button variant="secondary" onClick={() => onOpenChange(false)} disabled={update.isPending}>{t("common.action.cancel")}</Button><Button type="submit" loading={update.isPending}>{t("common.action.save")}</Button></>}>
      <FormGrid columns={2}>
        <Field label={t("employees.general.primaryAddress")} required error={errors.primary?.message} className="col-span-full"><Input {...register("primary")} /></Field>
        <Field label={t("employees.general.country")} required error={errors.country?.message}><Input {...register("country")} /></Field>
        <Field label={t("employees.general.state")} required error={errors.state?.message}><Input {...register("state")} /></Field>
        <Field label={t("employees.general.city")} required error={errors.city?.message}><Input {...register("city")} /></Field>
        <Field label={t("employees.general.postCode")} required error={errors.postCode?.message}><Input {...register("postCode")} /></Field>
      </FormGrid>
    </Modal>
  );
}

const emergencySchema = z.object({ fullName: z.string().trim().min(1, REQUIRED), phone: z.string().trim().min(1, REQUIRED) });
type EmergencyValues = z.infer<typeof emergencySchema>;

function EmergencyModal({ employee, open, onOpenChange }: { employee: EmployeeRecord; open: boolean; onOpenChange: (open: boolean) => void }) {
  const t = useT();
  const update = useUpdateEmployee();
  const { register, handleSubmit, reset, formState: { errors } } = useForm<EmergencyValues>({ resolver: zodResolver(emergencySchema), defaultValues: employee.emergencyContact });
  useEffect(() => { if (open) reset(employee.emergencyContact); }, [open, employee.emergencyContact, reset]);
  const submit = handleSubmit((values) =>
    update.mutate({ id: employee.id, patch: { emergencyContact: values } }, { onSuccess: () => { toast.success(t("employees.general.emergencyUpdated")); onOpenChange(false); }, onError: () => toast.error(t("employees.general.emergencyError")) }),
  );
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={t("employees.general.editEmergencyContact")} onSubmit={submit}
      footer={<><Button variant="secondary" onClick={() => onOpenChange(false)} disabled={update.isPending}>{t("common.action.cancel")}</Button><Button type="submit" loading={update.isPending}>{t("common.action.save")}</Button></>}>
      <FormGrid>
        <Field label={t("common.label.fullName")} required error={errors.fullName?.message}><Input {...register("fullName")} /></Field>
        <Field label={t("common.label.phone")} required error={errors.phone?.message}><Input {...register("phone")} /></Field>
      </FormGrid>
    </Modal>
  );
}

export function GeneralTab({ employee }: { employee: EmployeeRecord }) {
  const t = useT();
  const [editingPersonal, setEditingPersonal] = useState(false);
  const [addressOpen, setAddressOpen] = useState(false);
  const [emergencyOpen, setEmergencyOpen] = useState(false);

  return (
    <>
      <SectionCard title={t("employees.general.personalInfo")} action="edit" onAction={() => setEditingPersonal((v) => !v)}>
        {editingPersonal ? (
          <PersonalInfoForm key={employee.id} employee={employee} onDone={() => setEditingPersonal(false)} />
        ) : (
          <KeyValueGrid
            items={[
              { label: t("common.label.fullName"), value: employee.legalName },
              { label: t("employees.general.gender"), value: genderLabel(employee.gender) },
              { label: t("employees.general.dateOfBirth"), value: formatDate(employee.birthDate) },
              { label: t("employees.general.maritalStatus"), value: employee.maritalStatus ? tEnum("employees.maritalStatus", employee.maritalStatus) : null },
              { label: t("employees.general.nationality"), value: employee.nationality },
              { label: t("employees.general.personalTaxId"), value: employee.personalTaxId },
              { label: t("common.label.email"), value: employee.email },
              { label: t("employees.general.socialInsurance"), value: employee.socialInsurance },
              { label: t("employees.general.healthInsurance"), value: employee.healthInsurance },
              { label: t("common.label.phone"), value: employee.phone },
              ...(employee.workPhone ? [{ label: t("employees.general.workPhone"), value: employee.workPhone }] : []),
            ]}
          />
        )}
      </SectionCard>

      <SectionCard title={t("employees.general.address")} action="edit" onAction={() => setAddressOpen(true)}>
        <KeyValueGrid
          columns={1}
          items={[
            { label: t("employees.general.primaryAddress"), value: employee.address.primary },
            { label: t("employees.general.country"), value: employee.address.country },
            { label: t("employees.general.state"), value: employee.address.state },
            { label: t("employees.general.city"), value: employee.address.city },
            { label: t("employees.general.postCode"), value: employee.address.postCode },
          ]}
        />
      </SectionCard>

      <SectionCard title={t("employees.general.emergencyContact")} action="edit" onAction={() => setEmergencyOpen(true)}>
        <KeyValueGrid columns={1} items={[{ label: t("common.label.fullName"), value: employee.emergencyContact.fullName }, { label: t("common.label.phone"), value: employee.emergencyContact.phone }]} />
      </SectionCard>

      <AddressModal employee={employee} open={addressOpen} onOpenChange={setAddressOpen} />
      <EmergencyModal employee={employee} open={emergencyOpen} onOpenChange={setEmergencyOpen} />
    </>
  );
}
