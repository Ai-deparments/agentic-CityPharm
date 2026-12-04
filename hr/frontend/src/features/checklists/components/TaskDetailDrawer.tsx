// Narrow read-only task drawer (frame 83): Due Date, Onboarding For, Assignee, description; Cancel / Mark as Complete.
import { currentEmployeeId, employeeById } from "@/lib/directory";
import { useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { RichTextContent } from "@/components/shared/rich-text-editor";
import type { ChecklistKind, RunTask } from "../data/types";

export interface TaskDetailDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  task: RunTask | null;
  kind: ChecklistKind;
  /** The employee being onboarded / offboarded. */
  subjectId: string;
  saving?: boolean;
  onToggleComplete: (task: RunTask, completed: boolean) => void;
}

function Person({ id }: { id: string | null }) {
  const t = useT();
  const employee = employeeById(id);
  if (!employee) return <span className="text-sm font-medium text-ink-3">-</span>;
  const me = employee.id === currentEmployeeId();
  return (
    <span className="flex items-center gap-2.5">
      <Avatar name={employee.name} tint={employee.avatarTint} size="xs" />
      <span className="text-xs font-semibold text-ink">
        {employee.name}
        {me ? t("checklists.common.me") : ""}
      </span>
    </span>
  );
}

export function TaskDetailDrawer({ open, onOpenChange, task, kind, subjectId, saving = false, onToggleComplete }: TaskDetailDrawerProps) {
  const t = useT();
  const completed = Boolean(task?.completed);
  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={task?.name ?? t("checklists.detail.fallbackTitle")}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={saving}>
            {t("common.action.cancel")}
          </Button>
          <Button loading={saving} onClick={() => task && onToggleComplete(task, !completed)}>
            {completed ? t("checklists.detail.markIncomplete") : t("checklists.detail.markComplete")}
          </Button>
        </>
      }
    >
      {task ? (
        <dl className="flex flex-col gap-5">
          <div className="flex flex-col gap-1.5">
            <dt className="text-sm font-medium text-ink-3">{t("checklists.common.dueDate")}</dt>
            <dd className="text-sm font-bold text-ink">{formatDate(task.dueDate)}</dd>
          </div>
          <div className="flex flex-col gap-2">
            <dt className="text-sm font-medium text-ink-3">{t(`checklists.detail.subject.${kind}`)}</dt>
            <dd>
              <Person id={subjectId} />
            </dd>
          </div>
          <div className="flex flex-col gap-2">
            <dt className="text-sm font-medium text-ink-3">{t("checklists.common.assignee")}</dt>
            <dd>
              <Person id={task.assigneeId} />
            </dd>
          </div>
          {task.completedAt ? (
            <div className="flex flex-col gap-1.5">
              <dt className="text-sm font-medium text-ink-3">{t("checklists.detail.completedOn")}</dt>
              <dd className="text-sm font-bold text-ink">{formatDate(task.completedAt)}</dd>
            </div>
          ) : null}
          {task.description ? (
            <div className="pt-1">
              <RichTextContent html={task.description} className="text-xs! font-medium leading-5 text-ink" />
            </div>
          ) : (
            <p className="pt-1 text-xs font-medium text-ink-3">{t("checklists.common.noDescriptionDot")}</p>
          )}
        </dl>
      ) : null}
    </Drawer>
  );
}
