// Setting tab (frame 29): Account Settings (timezone) and Privacy (birthday visibility).
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button, Field, Modal, Select } from "@/components/ui";
import { useT } from "@/i18n";
import { KeyValueGrid } from "@/components/shared";
import { useUpdateEmployee } from "../../api/hooks";
import { BIRTHDAY_VISIBILITY_OPTIONS, TIMEZONES, type BirthdayVisibility, type EmployeeRecord } from "../../data/types";
import { SectionCard } from "./SectionCard";
import { WebAccountCard } from "./WebAccountCard";

function TimezoneModal({ employee, open, onOpenChange }: { employee: EmployeeRecord; open: boolean; onOpenChange: (o: boolean) => void }) {
  const t = useT();
  const update = useUpdateEmployee();
  const [timezone, setTimezone] = useState(employee.timezone);
  useEffect(() => { if (open) setTimezone(employee.timezone); }, [open, employee.timezone]);
  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title={t("employees.settings.editAccountSettings")}
      onSubmit={(event) => {
        event.preventDefault();
        update.mutate({ id: employee.id, patch: { timezone } }, { onSuccess: () => { toast.success(t("employees.settings.timezoneUpdated")); onOpenChange(false); }, onError: () => toast.error(t("employees.settings.timezoneError")) });
      }}
      footer={<><Button variant="secondary" onClick={() => onOpenChange(false)} disabled={update.isPending}>{t("common.action.cancel")}</Button><Button type="submit" loading={update.isPending}>{t("common.action.save")}</Button></>}
    >
      <Field label={t("employees.settings.timezone")} required>
        <Select options={TIMEZONES.map((tz) => ({ value: tz, label: tz }))} value={timezone} onValueChange={setTimezone} />
      </Field>
    </Modal>
  );
}

export function SettingTab({ employee }: { employee: EmployeeRecord }) {
  const t = useT();
  const update = useUpdateEmployee();
  const [timezoneOpen, setTimezoneOpen] = useState(false);
  const [privacyOpen, setPrivacyOpen] = useState(false);
  const [draftVisibility, setDraftVisibility] = useState<BirthdayVisibility>(employee.birthdayVisibility);
  useEffect(() => { if (privacyOpen) setDraftVisibility(employee.birthdayVisibility); }, [privacyOpen, employee.birthdayVisibility]);

  const saveVisibility = (value: BirthdayVisibility, onDone?: () => void) =>
    update.mutate({ id: employee.id, patch: { birthdayVisibility: value } }, { onSuccess: () => { toast.success(t("employees.settings.privacyUpdated")); onDone?.(); }, onError: () => toast.error(t("employees.settings.privacyError")) });

  return (
    <>
      <SectionCard title={t("employees.settings.accountSettings")} action="edit" onAction={() => setTimezoneOpen(true)}>
        <KeyValueGrid columns={1} items={[{ label: t("employees.settings.timezone"), value: employee.timezone }]} />
      </SectionCard>
      <SectionCard title={t("employees.settings.privacy")} action="edit" onAction={() => setPrivacyOpen(true)}>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="text-sm font-medium text-ink-2">{t("employees.settings.birthdayQuestion")}</p>
          <Select<BirthdayVisibility>
            aria-label={t("employees.settings.birthdayQuestion")}
            className="w-[180px]"
            options={BIRTHDAY_VISIBILITY_OPTIONS}
            value={employee.birthdayVisibility}
            disabled={update.isPending}
            onValueChange={(value) => value !== employee.birthdayVisibility && saveVisibility(value)}
          />
        </div>
      </SectionCard>
      <WebAccountCard employeeId={employee.id} />

      <TimezoneModal employee={employee} open={timezoneOpen} onOpenChange={setTimezoneOpen} />
      <Modal
        open={privacyOpen}
        onOpenChange={setPrivacyOpen}
        title={t("employees.settings.editPrivacy")}
        onSubmit={(event) => { event.preventDefault(); saveVisibility(draftVisibility, () => setPrivacyOpen(false)); }}
        footer={<><Button variant="secondary" onClick={() => setPrivacyOpen(false)} disabled={update.isPending}>{t("common.action.cancel")}</Button><Button type="submit" loading={update.isPending}>{t("common.action.save")}</Button></>}
      >
        <Field label={t("employees.settings.birthdayQuestion")} required>
          <Select<BirthdayVisibility> options={BIRTHDAY_VISIBILITY_OPTIONS} value={draftVisibility} onValueChange={setDraftVisibility} />
        </Field>
      </Modal>
    </>
  );
}
