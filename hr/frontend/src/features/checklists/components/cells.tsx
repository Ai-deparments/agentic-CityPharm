// Table cells shared by the To-Dos table and the per-employee task tables.
import { CalendarDays } from "lucide-react";
import { employeeById } from "@/data/people";
import { t } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { Avatar } from "@/components/ui/avatar";
import { Checkbox } from "@/components/ui/checkbox";
import { PersonCell } from "@/components/shared/person-cell";

export function TaskCell({ name, completed, pending, onToggle }: { name: string; completed: boolean; pending?: boolean; onToggle: (completed: boolean) => void }) {
  return (
    <span className="flex items-center gap-3" onClick={(event) => event.stopPropagation()}>
      <Checkbox
        size="sm"
        aria-label={completed ? t("checklists.common.markIncompleteAria", { name }) : t("checklists.common.markCompleteAria", { name })}
        checked={completed}
        disabled={pending}
        onCheckedChange={onToggle}
      />
      <span className={cn("text-xs font-medium text-ink transition-colors duration-150", completed && "text-ink-2 line-through")}>{name}</span>
    </span>
  );
}

export function DueDateCell({ date }: { date: string }) {
  return (
    <span className="flex items-center gap-2.5 whitespace-nowrap text-xs font-medium text-ink">
      <CalendarDays className="size-4 shrink-0 text-ink-3" strokeWidth={1.75} aria-hidden />
      {formatDate(date)}
    </span>
  );
}

export function EmployeeCell({ id, secondary }: { id: string | null; secondary?: string }) {
  const employee = employeeById(id);
  if (!employee) return <span className="text-xs font-medium text-ink-3">{t("checklists.common.unassigned")}</span>;
  return <PersonCell name={employee.name} secondary={secondary} avatar={<Avatar name={employee.name} tint={employee.avatarTint} size="xs" />} />;
}
