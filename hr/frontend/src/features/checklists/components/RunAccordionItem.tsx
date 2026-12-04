// One employee row on the Onboarding / Offboarding page (frames 84, 85, 87): collapsed header with progress, expanded task table.
import { Eye, Pencil, Plus, Trash2 } from "lucide-react";
import { employeeById } from "@/data/people";
import { useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import { AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { ProgressBar } from "@/components/ui/progress-bar";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { EmptyState } from "@/components/shared/empty-state";
import { DueDateCell, EmployeeCell, TaskCell } from "./cells";
import type { RunSummary, RunTask, TemplateKind } from "../data/types";

export interface RunAccordionItemProps {
  run: RunSummary;
  kind: TemplateKind;
  pendingTaskId: string | null;
  onToggleTask: (task: RunTask, completed: boolean) => void;
  onViewTask: (run: RunSummary, task: RunTask) => void;
  onEditTask: (run: RunSummary, task: RunTask) => void;
  onDeleteTask: (run: RunSummary, task: RunTask) => void;
  onAddTask: (run: RunSummary) => void;
  onEditRun: (run: RunSummary) => void;
}

export function RunAccordionItem({ run, kind, pendingTaskId, onToggleTask, onViewTask, onEditTask, onDeleteTask, onAddTask, onEditRun }: RunAccordionItemProps) {
  const t = useT();
  const employee = employeeById(run.employeeId);
  const name = employee?.name ?? t("checklists.common.unknownEmployee");
  const dateLabel = kind === "onboarding" ? t("checklists.common.joinDate") : kind === "probation" ? t("checklists.start.keyDate.probation") : t("checklists.common.lastWorkingDate");

  const columns: DataTableColumn<RunTask>[] = [
    {
      id: "name",
      header: t("checklists.common.task"),
      accessor: "name",
      sortable: false,
      minWidth: 320,
      cell: (task) => <TaskCell name={task.name} completed={task.completed} pending={pendingTaskId === task.id} onToggle={(completed) => onToggleTask(task, completed)} />,
    },
    { id: "dueDate", header: t("checklists.common.dueDate"), accessor: "dueDate", width: 190, cell: (task) => <DueDateCell date={task.dueDate} /> },
    { id: "assignee", header: t("checklists.common.assignee"), accessor: (task) => employeeById(task.assigneeId)?.name ?? "", sortable: false, width: 280, cell: (task) => <EmployeeCell id={task.assigneeId} /> },
    {
      id: "actions",
      header: t("common.label.action"),
      align: "right",
      width: 120,
      cell: (task) => (
        <span className="flex justify-end gap-2">
          {task.completed ? (
            <IconButton tone="view" aria-label={t("checklists.common.viewTaskAria", { name: task.name })} onClick={() => onViewTask(run, task)}>
              <Eye />
            </IconButton>
          ) : (
            <IconButton tone="edit" aria-label={t("checklists.common.editTaskAria", { name: task.name })} onClick={() => onEditTask(run, task)}>
              <Pencil />
            </IconButton>
          )}
          <IconButton tone="delete" aria-label={t("checklists.common.deleteTaskAria", { name: task.name })} onClick={() => onDeleteTask(run, task)}>
            <Trash2 />
          </IconButton>
        </span>
      ),
    },
  ];

  return (
    <AccordionItem value={run.id}>
      <AccordionTrigger
        chevron="left"
        aria-label={t("checklists.runs.rowAria", { name, percent: run.percent })}
        actions={
          <>
            <ProgressBar value={run.percent} showValue className="w-[76px]" aria-label={t("checklists.runs.progressAria", { name })} />
            <span className="w-[92px] whitespace-nowrap text-[11px] font-medium text-ink-3">{t("checklists.runs.progress", { done: run.done, total: run.total })}</span>
            <IconButton tone="edit" aria-label={t(`checklists.runs.editRunAria.${kind}`, { name })} onClick={() => onEditRun(run)}>
              <Pencil />
            </IconButton>
          </>
        }
      >
        <span className="flex items-center gap-4">
          <Avatar name={name} tint={employee?.avatarTint} size="md" />
          <span className="min-w-0">
            <span className="block truncate text-base font-semibold leading-6 text-ink">{name}</span>
            <span className="mt-0.5 block text-sm font-medium leading-5 text-ink-3">
              {dateLabel}
              <span className="mx-2.5">:</span>
              {formatDate(run.keyDate)}
            </span>
          </span>
        </span>
      </AccordionTrigger>
      <AccordionContent className="pt-0">
        <div className="-mt-1 border-t border-line pt-5">
          <DataTable
            columns={columns}
            data={run.tasks}
            footer="none"
            density="md"
            minWidth={820}
            entityLabel={t("checklists.common.tasksEntity")}
            aria-label={t("checklists.runs.tasksAria", { name })}
            empty={<EmptyState size="sm" title={t("checklists.runs.noTasks.title")} description={t("checklists.runs.noTasks.description")} />}
          />
          <div className="mt-4 flex justify-end">
            <Button variant="outline" size="sm" leadingIcon={<Plus />} onClick={() => onAddTask(run)}>
              {t("checklists.runs.addTask")}
            </Button>
          </div>
        </div>
      </AccordionContent>
    </AccordionItem>
  );
}
