// Checklist → Onboarding / Offboarding (frames 84, 85, 86, 87): per-employee accordion rows with task tables.
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { employeeById } from "@/data/people";
import { namesOf, useDirectory } from "@/lib/directory";
import { useT } from "@/i18n";
import { useCan } from "@/app/use-nav";
import { Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Accordion } from "@/components/ui/accordion";
import { Card } from "@/components/ui/card";
import { SearchInput } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { Select, toOptions } from "@/components/ui/select";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { RunAccordionItem } from "../components/RunAccordionItem";
import { RunEditDrawer } from "../components/RunEditDrawer";
import { StartRunDrawer } from "../components/StartRunDrawer";
import { TaskDetailDrawer } from "../components/TaskDetailDrawer";
import { TaskFormDrawer, type TaskFormValues } from "../components/TaskFormDrawer";
import { useTaskActions } from "../components/task-actions";
import { useDeleteRunTask, useRuns, useSaveRunTask, useSetTaskCompleted, useUpdateRun } from "../api/hooks";
import { RUN_STATUSES, runStatusLabel, type RunStatus, type RunSummary, type RunTask, type TemplateKind } from "../data/types";

type TaskTarget = { run: RunSummary; task: RunTask | null };

function RunsSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy>
      {Array.from({ length: 3 }, (_, index) => (
        <div key={index} className="flex h-[98px] items-center gap-4 rounded-card border border-line px-6">
          <Skeleton className="size-5 rounded-sm" />
          <Skeleton shape="circle" className="size-10" />
          <div className="flex flex-1 flex-col gap-2.5">
            <Skeleton className="h-3.5 w-36" />
            <Skeleton className="h-3 w-44" />
          </div>
          <Skeleton className="h-1.5 w-20" />
          <Skeleton className="h-3 w-24" />
          <Skeleton shape="block" className="size-8" />
        </div>
      ))}
    </div>
  );
}

export function RunsPage({ kind }: { kind: TemplateKind }) {
  const directory = useDirectory();
  const OFFICES = namesOf(directory.offices);
  const t = useT();
  const [office, setOffice] = useState<string>("");
  const [status, setStatus] = useState<RunStatus | "">("IN_PROGRESS");
  const [q, setQ] = useState("");
  const [expanded, setExpanded] = useState<string[]>([]);
  const [viewing, setViewing] = useState<TaskTarget | null>(null);
  const [editing, setEditing] = useState<TaskTarget | null>(null);
  const [deleting, setDeleting] = useState<TaskTarget | null>(null);
  const [editingRun, setEditingRun] = useState<RunSummary | null>(null);
  const [starting, setStarting] = useState(false);
  const canEdit = useCan()("hr.checklists.edit");

  const filters = useMemo(() => ({ office, status, q }), [office, status, q]);
  const { data, isLoading, isError, refetch } = useRuns(kind, filters);
  const setCompleted = useSetTaskCompleted();
  const saveTask = useSaveRunTask();
  const deleteTask = useDeleteRunTask();
  const taskActions = useTaskActions();
  const updateRun = useUpdateRun();

  const statusOptions: { value: RunStatus | ""; label: string }[] = [{ value: "", label: t("common.label.allStatus") }, ...RUN_STATUSES.map((value) => ({ value, label: runStatusLabel(value) }))];

  const toggleTask = (task: RunTask, completed: boolean) =>
    setCompleted.mutate(
      { id: task.id, completed },
      {
        onSuccess: () => {
          toast.success(completed ? t("checklists.todos.toast.completed") : t("checklists.todos.toast.incomplete"), { description: task.name });
          setViewing(null);
        },
        onError: () => toast.error(t("checklists.todos.toast.updateError")),
      },
    );

  const submitTask = (values: TaskFormValues) => {
    if (!editing) return;
    const input = {
      name: values.name,
      type: values.type,
      assigneeMode: values.assigneeMode,
      assigneeId: values.assigneeMode === "SPECIFIC" ? values.assigneeId : null,
      dueDate: values.dueDate ?? "",
      description: values.description,
    };
    saveTask.mutate(
      { id: editing.task?.id, runId: editing.run.id, input },
      {
        onSuccess: () => {
          toast.success(editing.task ? t("checklists.runs.toast.taskUpdated") : t("checklists.runs.toast.taskCreated"), { description: values.name });
          setEditing(null);
        },
        onError: () => toast.error(t("checklists.runs.toast.taskSaveError")),
      },
    );
  };

  // a template's task is put in the archive (it can be brought back), a task given by hand is deleted
  const archiving = deleting !== null && deleting.run.kind !== "manual";
  const confirmDelete = () => {
    if (!deleting?.task) return;
    const name = deleting.task.name;
    if (archiving) {
      taskActions.run({ ids: [deleting.task.id], action: "archive" }, () => setDeleting(null));
      return;
    }
    deleteTask.mutate(deleting.task.id, {
      onSuccess: () => {
        toast.success(t("checklists.runs.toast.taskDeleted"), { description: name });
        setDeleting(null);
      },
      onError: () => toast.error(t("checklists.runs.toast.taskDeleteError")),
    });
  };

  const editInitial = useMemo<Partial<TaskFormValues> | null>(() => {
    const task = editing?.task;
    if (!task) return null;
    return { name: task.name, type: task.type, assigneeMode: task.assigneeMode, assigneeId: task.assigneeId, dueDate: task.dueDate, description: task.description };
  }, [editing]);

  const runs = data ?? [];

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <PageHeader
          title={t(`checklists.runs.title.${kind}`)}
          subtitle={t("checklists.common.subtitle")}
          actions={
            <>
              <Select aria-label={t("common.label.office")} options={toOptions(OFFICES, t("common.label.allOffices"))} value={office} onValueChange={setOffice} className="w-[186px]" />
              <Select aria-label={t("common.label.status")} options={statusOptions} value={status} onValueChange={setStatus} className="w-[150px]" />
              <SearchInput placeholder={t("checklists.common.searchPlaceholder")} value={q} onValueChange={setQ} wrapperClassName="w-[310px] max-w-full" />
              {canEdit ? (
                <Button leadingIcon={<Play />} onClick={() => setStarting(true)}>
                  {t("checklists.start.button")}
                </Button>
              ) : null}
            </>
          }
        />
        {isLoading ? (
          <RunsSkeleton />
        ) : isError ? (
          <EmptyState
            title={t("checklists.runs.error.title")}
            description={t("checklists.runs.error.description")}
            action={
              <button type="button" className="text-sm font-semibold text-brand" onClick={() => refetch()}>
                {t("common.action.tryAgain")}
              </button>
            }
          />
        ) : runs.length === 0 ? (
          <EmptyState
            title={q ? t("checklists.runs.empty.search") : t(`checklists.runs.empty.${kind}`)}
            description={q ? t("checklists.runs.empty.searchHint") : t("checklists.runs.empty.filterHint")}
          />
        ) : (
          <Accordion type="multiple" value={expanded} onValueChange={setExpanded}>
            {runs.map((run) => (
              <RunAccordionItem
                key={run.id}
                run={run}
                kind={kind}
                pendingTaskId={setCompleted.isPending ? (setCompleted.variables?.id ?? null) : null}
                onToggleTask={toggleTask}
                onViewTask={(r, task) => setViewing({ run: r, task })}
                onEditTask={(r, task) => setEditing({ run: r, task })}
                onDeleteTask={(r, task) => setDeleting({ run: r, task })}
                onAddTask={(r) => setEditing({ run: r, task: null })}
                onEditRun={setEditingRun}
              />
            ))}
          </Accordion>
        )}
      </Card>

      <TaskDetailDrawer
        open={viewing !== null}
        onOpenChange={(open) => !open && setViewing(null)}
        task={viewing?.task ?? null}
        kind={kind}
        subjectId={viewing?.run.employeeId ?? ""}
        saving={setCompleted.isPending}
        onToggleComplete={toggleTask}
      />
      <StartRunDrawer open={starting} onOpenChange={setStarting} kind={kind} />
      <TaskFormDrawer open={editing !== null} onOpenChange={(open) => !open && setEditing(null)} mode="run" kind={kind} initial={editInitial} saving={saveTask.isPending} onSubmit={submitTask} />
      <RunEditDrawer
        open={editingRun !== null}
        onOpenChange={(open) => !open && setEditingRun(null)}
        run={editingRun}
        kind={kind}
        saving={updateRun.isPending}
        onSubmit={(values) =>
          editingRun &&
          updateRun.mutate(
            { id: editingRun.id, patch: values },
            {
              onSuccess: () => {
                toast.success(t("checklists.runs.toast.runUpdated"), { description: employeeById(editingRun.employeeId)?.name });
                setEditingRun(null);
              },
              onError: () => toast.error(t("checklists.runs.toast.runUpdateError")),
            },
          )
        }
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t(archiving ? "checklists.runs.archiveTask.title" : "checklists.runs.deleteTask.title")}
        description={t(archiving ? "checklists.runs.archiveTask.description" : "checklists.runs.deleteTask.description", { task: deleting?.task?.name ?? "", name: employeeById(deleting?.run.employeeId)?.name ?? t("checklists.runs.deleteTask.fallbackName") })}
        confirmLabel={archiving ? t("checklists.tasks.action.archive") : undefined}
        loading={deleteTask.isPending || taskActions.pending}
        onConfirm={confirmDelete}
      />
    </Page>
  );
}
