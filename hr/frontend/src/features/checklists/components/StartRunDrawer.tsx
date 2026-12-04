// «Boshlash»: start a checklist for one person from a template (POST checklists/runs/start). Due dates count from the key date.
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { useT } from "@/i18n";
import { companyToday } from "@/lib/company-date";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { EmployeePicker } from "./EmployeePicker";
import { useStartRun, useTemplates } from "../api/hooks";
import type { TemplateKind } from "../data/types";

export interface StartRunDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  kind: TemplateKind;
  /** Fixed person (their own page); else picked here. */
  employeeId?: string | null;
  onStarted?: () => void;
}

export function StartRunDrawer({ open, onOpenChange, kind, employeeId = null, onStarted }: StartRunDrawerProps) {
  const t = useT();
  const templates = useTemplates(kind);
  const start = useStartRun();
  const [person, setPerson] = useState<string | null>(employeeId);
  const [templateId, setTemplateId] = useState<string>("");
  const [keyDate, setKeyDate] = useState<string | null>(companyToday());

  const options = useMemo(() => (templates.data ?? []).map((tpl) => ({ value: tpl.id, label: tpl.isDefault ? `${tpl.name} · ${t("checklists.settings.default")}` : tpl.name })), [templates.data, t]);

  useEffect(() => {
    if (!open) return;
    setPerson(employeeId);
    setKeyDate(companyToday());
    const preferred = (templates.data ?? []).find((tpl) => tpl.isDefault) ?? templates.data?.[0];
    setTemplateId(preferred?.id ?? "");
  }, [open, employeeId, templates.data]);

  const ready = Boolean(person && templateId && keyDate);
  const submit = () => {
    if (!person || !templateId || !keyDate) return;
    start.mutate(
      { employeeId: person, templateId, keyDate },
      {
        onSuccess: () => {
          toast.success(t("checklists.start.toast.started"));
          onOpenChange(false);
          onStarted?.();
        },
        onError: () => toast.error(t("checklists.start.toast.error")),
      },
    );
  };

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={t("checklists.start.title")}
      description={t(`checklists.kind.${kind}`)}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={start.isPending}>
            {t("common.action.cancel")}
          </Button>
          <Button onClick={submit} loading={start.isPending} disabled={!ready}>
            {t("checklists.start.button")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-7">
        {employeeId ? null : (
          <Field label={t("checklists.start.employee")} required>
            <EmployeePicker value={person} onChange={setPerson} placeholder={t("checklists.taskForm.searchEmployee")} />
          </Field>
        )}
        <Field label={t("checklists.start.template")} required hint={options.length ? undefined : t("checklists.start.noTemplates")}>
          <Select options={options} value={templateId} onValueChange={setTemplateId} placeholder={t("checklists.start.pickTemplate")} disabled={!options.length} />
        </Field>
        <Field label={t(`checklists.start.keyDate.${kind}`)} required>
          <DatePicker value={keyDate} onChange={setKeyDate} />
        </Field>
        <p className="rounded-sm bg-subtle px-4 py-3 text-xs font-medium leading-5 text-ink-2">{t("checklists.start.hint")}</p>
      </div>
    </Drawer>
  );
}
