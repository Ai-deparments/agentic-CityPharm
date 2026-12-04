// Checklist → To-Dos (frames 82, 83): my tasks across every onboarding / offboarding checklist.
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { employeeById } from "@/data/people";
import { tEnum, useT } from "@/i18n";
import { Card } from "@/components/ui/card";
import { SearchInput } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { DueDateCell, EmployeeCell, TaskCell } from "../components/cells";
import { TaskDetailDrawer } from "../components/TaskDetailDrawer";
import { useSetTaskCompleted, useTodos } from "../api/hooks";
import type { TodoStatusFilter } from "../api/checklists-api";
import type { Todo } from "../data/types";

export function TodosPage() {
  const t = useT();
  const [status, setStatus] = useState<TodoStatusFilter>("IN_PROGRESS");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<Todo | null>(null);
  const filters = useMemo(() => ({ status, q }), [status, q]);
  const { data, isLoading, isError, refetch } = useTodos(filters);
  const setCompleted = useSetTaskCompleted();

  const statusOptions: { value: TodoStatusFilter; label: string }[] = [
    { value: "", label: t("common.label.all") },
    { value: "IN_PROGRESS", label: t("checklists.runStatus.IN_PROGRESS") },
    { value: "COMPLETED", label: t("checklists.runStatus.COMPLETED") },
  ];

  const toggle = (todo: Todo, completed: boolean) => {
    setCompleted.mutate(
      { id: todo.id, completed },
      {
        onSuccess: () => {
          toast.success(completed ? t("checklists.todos.toast.completed") : t("checklists.todos.toast.incomplete"), {
            description: todo.name,
            action: { label: t("checklists.todos.toast.undo"), onClick: () => setCompleted.mutate({ id: todo.id, completed: !completed }) },
          });
          setSelected(null);
        },
        onError: () => toast.error(t("checklists.todos.toast.updateError")),
      },
    );
  };

  const columns: DataTableColumn<Todo>[] = [
    {
      id: "name",
      header: t("checklists.common.task"),
      accessor: "name",
      sortable: false,
      minWidth: 360,
      cell: (todo) => <TaskCell name={todo.name} completed={todo.completed} pending={setCompleted.isPending && setCompleted.variables?.id === todo.id} onToggle={(completed) => toggle(todo, completed)} />,
    },
    { id: "dueDate", header: t("checklists.common.dueDate"), accessor: "dueDate", width: 190, cell: (todo) => <DueDateCell date={todo.dueDate} /> },
    {
      id: "checklist",
      header: t("checklists.todos.column.checklist"),
      accessor: (todo) => employeeById(todo.runEmployeeId)?.name ?? "",
      sortable: false,
      width: 420,
      cell: (todo) => <EmployeeCell id={todo.runEmployeeId} secondary={tEnum("checklists.kind", todo.runKind)} />,
    },
  ];

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <PageHeader
          title={t("checklists.todos.title")}
          subtitle={t("checklists.common.subtitle")}
          actions={
            <>
              <Select aria-label={t("common.label.status")} options={statusOptions} value={status} onValueChange={setStatus} className="w-[150px]" />
              <SearchInput placeholder={t("checklists.common.searchPlaceholder")} value={q} onValueChange={setQ} wrapperClassName="w-[404px] max-w-full" />
            </>
          }
        />
        {isError ? (
          <EmptyState
            title={t("checklists.todos.error.title")}
            description={t("checklists.todos.error.description")}
            action={
              <button type="button" className="text-sm font-semibold text-brand" onClick={() => refetch()}>
                {t("common.action.tryAgain")}
              </button>
            }
          />
        ) : (
          <DataTable
            columns={columns}
            data={data ?? []}
            loading={isLoading}
            defaultPageSize={10}
            pageSizeOptions={[10, 20, 50]}
            defaultSort={{ id: "dueDate", desc: true }}
            onRowClick={setSelected}
            entityLabel={t("common.pagination.entries")}
            minWidth={880}
            aria-label={t("checklists.todos.tableAria")}
            empty={
              <EmptyState
                size="sm"
                title={q ? t("checklists.common.noTasksMatch") : status === "COMPLETED" ? t("checklists.todos.empty.completed") : t("checklists.todos.empty.caughtUp")}
                description={q ? t("checklists.common.tryOtherKeyword") : t("checklists.todos.empty.description")}
              />
            }
          />
        )}
      </Card>
      <TaskDetailDrawer
        open={selected !== null}
        onOpenChange={(open) => !open && setSelected(null)}
        task={selected}
        kind={selected?.runKind ?? "onboarding"}
        subjectId={selected?.runEmployeeId ?? ""}
        saving={setCompleted.isPending}
        onToggleComplete={(_task, completed) => selected && toggle(selected, completed)}
      />
    </Page>
  );
}
