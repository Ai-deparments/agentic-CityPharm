// The bar that takes the filters' place while tasks are selected: «N ta tanlandi», a cross that clears the choice,
// and what can be done to all of them at once (the server checks each task and says what it skipped).
import { useState } from "react";
import { Archive, BellRing, CalendarClock, Check, RotateCcw, Trash2, UserRoundCog, X } from "lucide-react";
import { useT } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { DueChooser } from "./task-actions";
import { EmployeePicker } from "./EmployeePicker";
import type { BulkInput } from "../api/checklists-api";
import type { TaskRow } from "../data/types";

/** The full words on a laptop, a short one on a phone (two buttons a row). */
function Label({ full, short }: { full: string; short: string }) {
  return (
    <>
      <span className="truncate sm:hidden">{short}</span>
      <span className="hidden sm:inline">{full}</span>
    </>
  );
}

export interface TaskBulkBarProps {
  rows: TaskRow[];
  canEdit: boolean;
  pending: boolean;
  onClear: () => void;
  onAct: (input: Omit<BulkInput, "ids">) => void;
}

export function TaskBulkBar({ rows, canEdit, pending, onClear, onAct }: TaskBulkBarProps) {
  const t = useT();
  const [dueOpen, setDueOpen] = useState(false);
  const [assignOpen, setAssignOpen] = useState(false);
  const [assignee, setAssignee] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const anyOpen = rows.some((r) => r.status === "open");
  const anyClosed = rows.some((r) => r.status !== "open");
  const deletable = rows.filter((r) => r.deletable).length;

  return (
    <div
      role="toolbar"
      aria-label={t("checklists.tasks.bulk.aria")}
      className="sticky top-2 z-20 grid grid-cols-2 items-center gap-2 rounded-control border border-line bg-surface p-2 shadow-raised sm:flex sm:min-h-12 sm:flex-wrap [&>button]:min-w-0 max-sm:[&>button]:px-3"
    >
      <span className="col-span-2 flex items-center gap-1 pr-2">
        <button
          type="button"
          onClick={onClear}
          aria-label={t("checklists.tasks.bulk.clear")}
          title={t("checklists.tasks.bulk.clear")}
          className="grid size-9 place-items-center rounded-full text-ink-2 outline-none transition-colors duration-150 hover:bg-subtle hover:text-ink focus-visible:shadow-focus"
        >
          <X className="size-[18px]" strokeWidth={2} />
        </button>
        <span className="whitespace-nowrap text-sm font-bold text-ink" aria-live="polite">
          {t("checklists.tasks.bulk.selected", { n: rows.length })}
        </span>
      </span>
      {anyOpen ? (
        <Button size="sm" variant="outline" leadingIcon={<Check />} disabled={pending} onClick={() => onAct({ action: "done" })}>
          {t("checklists.tasks.action.done")}
        </Button>
      ) : null}
      {canEdit && anyOpen ? (
        <Popover open={dueOpen} onOpenChange={setDueOpen}>
          <PopoverTrigger asChild>
            <Button size="sm" variant="outline" leadingIcon={<CalendarClock />} disabled={pending}>
              <Label full={t("checklists.tasks.action.due")} short={t("checklists.tasks.action.dueShort")} />
            </Button>
          </PopoverTrigger>
          <PopoverContent>
            <DueChooser
              onPick={(date) => {
                setDueOpen(false);
                onAct({ action: "due", dueDate: date });
              }}
            />
          </PopoverContent>
        </Popover>
      ) : null}
      {canEdit && anyOpen ? (
        <Popover open={assignOpen} onOpenChange={setAssignOpen}>
          <PopoverTrigger asChild>
            <Button size="sm" variant="outline" leadingIcon={<UserRoundCog />} disabled={pending}>
              <Label full={t("checklists.tasks.action.assignee")} short={t("checklists.tasks.action.assigneeShort")} />
            </Button>
          </PopoverTrigger>
          <PopoverContent className="w-[320px] max-w-[calc(100vw-32px)]">
            <div className="flex flex-col gap-3">
              <p className="text-sm font-bold text-ink">{t("checklists.tasks.assign.title")}</p>
              <EmployeePicker value={assignee} onChange={setAssignee} placeholder={t("checklists.taskForm.searchEmployee")} />
              <Button
                size="sm"
                disabled={!assignee}
                onClick={() => {
                  if (!assignee) return;
                  setAssignOpen(false);
                  onAct({ action: "assignee", assigneeId: assignee });
                }}
              >
                {t("checklists.tasks.assign.apply")}
              </Button>
            </div>
          </PopoverContent>
        </Popover>
      ) : null}
      {canEdit && rows.some((r) => r.status !== "archived") ? (
        <Button size="sm" variant="outline" leadingIcon={<Archive />} disabled={pending} onClick={() => onAct({ action: "archive" })}>
          {t("checklists.tasks.action.archive")}
        </Button>
      ) : null}
      {anyClosed ? (
        <Button size="sm" variant="outline" leadingIcon={<RotateCcw />} disabled={pending} onClick={() => onAct({ action: "reopen" })}>
          {t("checklists.tasks.action.reopen")}
        </Button>
      ) : null}
      {canEdit && anyOpen ? (
        <Button size="sm" variant="outline" leadingIcon={<BellRing />} disabled={pending} onClick={() => onAct({ action: "remind" })}>
          <Label full={t("checklists.tasks.action.remind")} short={t("checklists.tasks.action.remindShort")} />
        </Button>
      ) : null}
      {canEdit && deletable > 0 ? (
        <Button size="sm" variant="ghost" className="text-danger hover:bg-danger-soft" leadingIcon={<Trash2 />} disabled={pending} onClick={() => setConfirmDelete(true)}>
          {t("checklists.tasks.action.delete")}
        </Button>
      ) : null}
      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={t("checklists.tasks.delete.title", { n: deletable })}
        description={t("checklists.tasks.delete.description")}
        onConfirm={() => {
          setConfirmDelete(false);
          onAct({ action: "delete" });
        }}
      />
    </div>
  );
}
