// One task accordion card on the template detail page (frame 90), sortable by its grip handle.
import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { GripVertical, Pencil, Trash2 } from "lucide-react";
import { employeeById } from "@/data/people";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { IconButton } from "@/components/ui/icon-button";
import { RichTextContent } from "@/components/shared/rich-text-editor";
import { TaskTypeBadge } from "./TaskTypeBadge";
import { assigneeModeLabel, describeDueRule, type TemplateKind, type TemplateTask } from "../data/types";

export interface TemplateTaskItemProps {
  task: TemplateTask;
  kind: TemplateKind;
  sortable: boolean;
  onEdit: (task: TemplateTask) => void;
  onDelete: (task: TemplateTask) => void;
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-6">
      <dt className="w-[200px] shrink-0 text-sm font-medium leading-5 text-ink-3">{label}</dt>
      <dd className="min-w-0 text-sm font-semibold leading-5 text-ink">{children}</dd>
    </div>
  );
}

export function TemplateTaskItem({ task, kind, sortable, onEdit, onDelete }: TemplateTaskItemProps) {
  const t = useT();
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id: task.id, disabled: !sortable });
  const assignee = task.assigneeMode === "SPECIFIC" ? (employeeById(task.assigneeId)?.name ?? assigneeModeLabel("SPECIFIC")) : assigneeModeLabel(task.assigneeMode);
  const name = task.name;

  return (
    <AccordionItem
      ref={setNodeRef}
      value={task.id}
      style={{ transform: CSS.Translate.toString(transform), transition }}
      className={cn("relative", isDragging && "z-10 shadow-raised")}
    >
      <AccordionTrigger
        chevron="left"
        actions={
          <>
            {sortable ? (
              <IconButton
                ref={setActivatorNodeRef}
                variant="ghost"
                aria-label={t("checklists.common.reorderTaskAria", { name })}
                className="cursor-grab touch-none text-ink-3 active:cursor-grabbing"
                {...attributes}
                {...listeners}
              >
                <GripVertical />
              </IconButton>
            ) : null}
            <IconButton tone="edit" aria-label={t("checklists.common.editTaskAria", { name })} onClick={() => onEdit(task)}>
              <Pencil />
            </IconButton>
            <IconButton tone="delete" aria-label={t("checklists.common.deleteTaskAria", { name })} onClick={() => onDelete(task)}>
              <Trash2 />
            </IconButton>
          </>
        }
      >
        <span className="flex min-w-0 items-center gap-3">
          <span className="truncate text-lg font-semibold leading-6">{task.name}</span>
          <TaskTypeBadge type={task.type} />
        </span>
      </AccordionTrigger>
      <AccordionContent className="pt-0">
        <dl className="flex flex-col gap-4 border-t border-line pt-5">
          <Row label={t("checklists.taskForm.name")}>{task.name}</Row>
          <Row label={t("checklists.common.assignee")}>{assignee}</Row>
          <Row label={t("checklists.common.dueDate")}>{describeDueRule(task, kind)}</Row>
          <Row label={t("common.label.description")}>{task.description ? <RichTextContent html={task.description} className="font-semibold leading-6" /> : <span className="text-ink-3">-</span>}</Row>
        </dl>
      </AccordionContent>
    </AccordionItem>
  );
}
