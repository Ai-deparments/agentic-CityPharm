// A task given by hand (HR, hr.checklists.edit): to whom, about whom, by when. It lands in the person's «Qoʻlda» list and goes to them in the bot.
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { useT } from "@/i18n";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { EmployeePicker } from "./EmployeePicker";
import { useCreateTask } from "../api/hooks";

export interface NewTaskDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Prefilled «Kim haqida» (a person's page). */
  aboutId?: string | null;
}

export function NewTaskDrawer({ open, onOpenChange, aboutId = null }: NewTaskDrawerProps) {
  const t = useT();
  const create = useCreateTask();
  const [name, setName] = useState("");
  const [assignee, setAssignee] = useState<string | null>(null);
  const [about, setAbout] = useState<string | null>(aboutId);
  const [due, setDue] = useState<string | null>(null);
  const [description, setDescription] = useState("");

  useEffect(() => {
    if (!open) return;
    setName("");
    setAssignee(null);
    setAbout(aboutId);
    setDue(null);
    setDescription("");
  }, [open, aboutId]);

  const ready = name.trim().length > 0 && Boolean(assignee);
  const submit = () => {
    if (!assignee || !name.trim()) return;
    create.mutate(
      { name: name.trim(), assigneeId: assignee, aboutId: about, dueDate: due, description: description.trim() },
      {
        onSuccess: (row) => {
          toast.success(t("checklists.tasks.toast.created"), { description: row.name });
          onOpenChange(false);
        },
        onError: () => toast.error(t("checklists.tasks.toast.createError")),
      },
    );
  };

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={t("checklists.tasks.form.title")}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={create.isPending}>
            {t("common.action.cancel")}
          </Button>
          <Button onClick={submit} loading={create.isPending} disabled={!ready}>
            {t("common.action.create")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-7">
        <Field label={t("checklists.taskForm.name")} required>
          <Input placeholder={t("checklists.taskForm.namePlaceholder")} value={name} onChange={(event) => setName(event.target.value)} maxLength={200} />
        </Field>
        <Field label={t("checklists.tasks.form.assignee")} required>
          <EmployeePicker value={assignee} onChange={setAssignee} placeholder={t("checklists.taskForm.searchEmployee")} />
        </Field>
        <Field label={t("checklists.tasks.form.about")} hint={t("checklists.tasks.form.aboutHint")}>
          <EmployeePicker value={about} onChange={setAbout} placeholder={t("checklists.taskForm.searchEmployee")} />
        </Field>
        <Field label={t("checklists.tasks.form.due")}>
          <DatePicker value={due} onChange={setDue} />
        </Field>
        <Field label={t("common.label.description")}>
          <Input placeholder={t("checklists.taskForm.descriptionPlaceholder")} value={description} onChange={(event) => setDescription(event.target.value)} />
        </Field>
        <p className="rounded-sm bg-subtle px-4 py-3 text-xs font-medium leading-5 text-ink-2">{t("checklists.tasks.form.botHint")}</p>
      </div>
    </Drawer>
  );
}
