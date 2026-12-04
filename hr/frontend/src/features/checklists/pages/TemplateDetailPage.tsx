// Checklist → Setting → template detail (frames 90, 91): task accordions with type badges; add / edit / delete / reorder.
import { useEffect, useMemo, useState } from "react";
import { Navigate, useParams } from "react-router";
import { toast } from "sonner";
import { DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, arrayMove, sortableKeyboardCoordinates, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { restrictToVerticalAxis } from "./dnd-modifiers";
import { Plus } from "lucide-react";
import { useT } from "@/i18n";
import { Accordion } from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { SearchInput } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { TaskFormDrawer, type TaskFormValues } from "../components/TaskFormDrawer";
import { TemplateTaskItem } from "../components/TemplateTaskItem";
import { useDeleteTemplateTask, useReorderTemplateTasks, useSaveTemplateTask, useTemplate, useTemplateTasks } from "../api/hooks";
import type { TemplateKind, TemplateTask } from "../data/types";
import { settingsPath } from "./SettingsPage";

const NO_TASKS: TemplateTask[] = [];

function TasksSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy>
      {Array.from({ length: 5 }, (_, index) => (
        <div key={index} className="flex h-[78px] items-center gap-4 rounded-card border border-line px-6">
          <Skeleton className="size-5 rounded-sm" />
          <Skeleton className="h-4 w-64" />
          <Skeleton className="h-5 w-20 rounded-[6px]" />
          <span className="flex-1" />
          <Skeleton shape="block" className="size-8" />
          <Skeleton shape="block" className="size-8" />
        </div>
      ))}
    </div>
  );
}

export function TemplateDetailPage() {
  const t = useT();
  const { templateId = "" } = useParams();
  const [q, setQ] = useState("");
  const template = useTemplate(templateId);
  const tasks = useTemplateTasks(templateId, q);
  const save = useSaveTemplateTask();
  const remove = useDeleteTemplateTask();
  const reorder = useReorderTemplateTasks();
  const [expanded, setExpanded] = useState<string[]>([]);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<TemplateTask | null>(null);
  const [deleting, setDeleting] = useState<TemplateTask | null>(null);
  const [order, setOrder] = useState<string[]>([]);

  const kind: TemplateKind = template.data?.kind ?? "onboarding";
  const loaded = tasks.data ?? NO_TASKS;

  // Local order for optimistic drag; follows the server list when it changes.
  useEffect(() => {
    setOrder(loaded.map((task) => task.id));
  }, [loaded]);

  // Expand the first task once, as in the reference frame.
  useEffect(() => {
    if (loaded.length > 0) setExpanded((current) => (current.length === 0 && loaded[0] ? [loaded[0].id] : current));
  }, [loaded]);

  const ordered = useMemo(() => {
    const byId = new Map(loaded.map((task) => [task.id, task]));
    return order.flatMap((id) => (byId.get(id) ? [byId.get(id) as TemplateTask] : []));
  }, [loaded, order]);

  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }), useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));

  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return;
    const from = order.indexOf(String(active.id));
    const to = order.indexOf(String(over.id));
    if (from === -1 || to === -1) return;
    const next = arrayMove(order, from, to);
    setOrder(next);
    reorder.mutate(next, {
      onSuccess: () => toast.success(t("checklists.template.toast.orderSaved")),
      onError: () => {
        toast.error(t("checklists.template.toast.orderError"));
        setOrder(loaded.map((task) => task.id));
      },
    });
  };

  const initial = useMemo<Partial<TaskFormValues> | null>(
    () =>
      editing
        ? {
            name: editing.name,
            type: editing.type,
            assigneeMode: editing.assigneeMode,
            assigneeId: editing.assigneeId,
            dueOffsetDays: editing.dueOffsetDays,
            dueAnchor: editing.dueAnchor,
            description: editing.description,
          }
        : null,
    [editing],
  );

  const submit = (values: TaskFormValues) =>
    save.mutate(
      {
        id: editing?.id,
        templateId,
        input: {
          name: values.name,
          type: values.type,
          assigneeMode: values.assigneeMode,
          assigneeId: values.assigneeMode === "SPECIFIC" ? values.assigneeId : null,
          dueOffsetDays: values.dueAnchor === "ON" ? 0 : values.dueOffsetDays,
          dueAnchor: values.dueAnchor,
          description: values.description,
        },
      },
      {
        onSuccess: () => {
          toast.success(editing ? t("checklists.runs.toast.taskUpdated") : t("checklists.runs.toast.taskCreated"), { description: values.name });
          setFormOpen(false);
          setEditing(null);
        },
        onError: () => toast.error(t("checklists.runs.toast.taskSaveError")),
      },
    );

  const confirmDelete = () => {
    if (!deleting) return;
    const name = deleting.name;
    remove.mutate(deleting.id, {
      onSuccess: () => {
        toast.success(t("checklists.runs.toast.taskDeleted"), { description: name });
        setDeleting(null);
      },
      onError: () => toast.error(t("checklists.runs.toast.taskDeleteError")),
    });
  };

  if (!template.isLoading && !template.data) return <Navigate to="/checklist/settings" replace />;

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <PageHeader
          title={t("checklists.settings.title")}
          breadcrumb={[{ label: t(`checklists.settings.category.${kind}`), to: settingsPath(kind) }, { label: template.data?.name ?? t("checklists.template.detailFallback") }]}
          actions={
            <>
              <SearchInput placeholder={t("checklists.common.searchPlaceholder")} value={q} onValueChange={setQ} wrapperClassName="w-[400px] max-w-full" />
              <Button
                leadingIcon={<Plus />}
                onClick={() => {
                  setEditing(null);
                  setFormOpen(true);
                }}
              >
                {t("checklists.template.newTask")}
              </Button>
            </>
          }
        />
        {tasks.isLoading || template.isLoading ? (
          <TasksSkeleton />
        ) : tasks.isError ? (
          <EmptyState
            title={t("checklists.template.error.title")}
            description={t("checklists.template.error.description")}
            action={
              <button type="button" className="text-sm font-semibold text-brand" onClick={() => tasks.refetch()}>
                {t("common.action.tryAgain")}
              </button>
            }
          />
        ) : ordered.length === 0 ? (
          <EmptyState
            title={q ? t("checklists.common.noTasksMatch") : t("checklists.template.empty.title")}
            description={q ? t("checklists.common.tryOtherKeyword") : t("checklists.template.empty.description")}
            action={
              q ? undefined : (
                <Button leadingIcon={<Plus />} onClick={() => setFormOpen(true)}>
                  {t("checklists.template.newTask")}
                </Button>
              )
            }
          />
        ) : (
          <DndContext sensors={sensors} collisionDetection={closestCenter} modifiers={[restrictToVerticalAxis]} onDragEnd={onDragEnd}>
            <SortableContext items={order} strategy={verticalListSortingStrategy}>
              <Accordion type="multiple" value={expanded} onValueChange={setExpanded}>
                {ordered.map((task) => (
                  <TemplateTaskItem
                    key={task.id}
                    task={task}
                    kind={kind}
                    sortable={!q}
                    onEdit={(t) => {
                      setEditing(t);
                      setFormOpen(true);
                    }}
                    onDelete={setDeleting}
                  />
                ))}
              </Accordion>
            </SortableContext>
          </DndContext>
        )}
      </Card>

      <TaskFormDrawer
        open={formOpen}
        onOpenChange={(open) => {
          setFormOpen(open);
          if (!open) setEditing(null);
        }}
        mode="template"
        kind={kind}
        initial={initial}
        saving={save.isPending}
        onSubmit={submit}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("checklists.runs.deleteTask.title")}
        description={t("checklists.template.deleteTask.description", { task: deleting?.name ?? "" })}
        loading={remove.isPending}
        onConfirm={confirmDelete}
      />
    </Page>
  );
}
