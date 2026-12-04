// The company-wide task table (Vazifalar page, a person's page): task, source, to whom, about whom, due date, bot, who gave it.
import { Link } from "react-router";
import { toast } from "sonner";
import { CalendarDays } from "lucide-react";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { TaskCell } from "./cells";
import { useSetTaskCompleted } from "../api/hooks";
import { taskSourceLabel, type TaskRow, type TaskSource } from "../data/types";

const SOURCE_TONE: Record<TaskSource, BadgeTone> = { onboarding: "success", probation: "info", offboarding: "orange", manual: "neutral", agent: "violet" };

export const personPath = (employeeId: string) => `/checklist/people/${encodeURIComponent(employeeId)}`;

function PersonLink({ id, name }: { id: string | null; name: string }) {
  const t = useT();
  if (!id || !name) return <span className="text-xs font-medium text-ink-3">{t("checklists.tasks.nobody")}</span>;
  return (
    <Link to={personPath(id)} onClick={(event) => event.stopPropagation()} className="text-xs font-semibold text-ink hover:text-brand hover:underline" aria-label={t("checklists.tasks.openPerson", { name })}>
      {name}
    </Link>
  );
}

export interface TaskTableProps {
  rows: TaskRow[];
  loading?: boolean;
  empty: React.ReactNode;
  onRowClick?: (row: TaskRow) => void;
  /** Hide a column that says the same thing on every row (a person's page). */
  hide?: readonly ("assignee" | "about")[];
}

export function TaskTable({ rows, loading = false, empty, onRowClick, hide = [] }: TaskTableProps) {
  const t = useT();
  const setCompleted = useSetTaskCompleted();
  const toggle = (row: TaskRow, completed: boolean) =>
    setCompleted.mutate(
      { id: row.id, completed },
      {
        onSuccess: () => toast.success(completed ? t("checklists.todos.toast.completed") : t("checklists.todos.toast.incomplete"), { description: row.name }),
        onError: () => toast.error(t("checklists.todos.toast.updateError")),
      },
    );

  const columns: DataTableColumn<TaskRow>[] = [
    {
      id: "name",
      header: t("checklists.common.task"),
      accessor: "name",
      minWidth: 300,
      cell: (row) => <TaskCell name={row.name} completed={row.completed} pending={setCompleted.isPending && setCompleted.variables?.id === row.id} onToggle={(completed) => toggle(row, completed)} />,
    },
    {
      id: "source",
      header: t("checklists.tasks.column.source"),
      accessor: "source",
      width: 150,
      cell: (row) => (
        <Badge tone={SOURCE_TONE[row.source]} caps={false}>
          {taskSourceLabel(row.source)}
        </Badge>
      ),
    },
    ...(hide.includes("assignee") ? [] : [{ id: "assignee", header: t("checklists.tasks.column.assignee"), accessor: "assigneeName" as const, width: 190, cell: (row: TaskRow) => <PersonLink id={row.assigneeId} name={row.assigneeName} /> }]),
    ...(hide.includes("about") ? [] : [{ id: "about", header: t("checklists.tasks.column.about"), accessor: "aboutName" as const, width: 190, cell: (row: TaskRow) => <PersonLink id={row.runEmployeeId} name={row.aboutName} /> }]),
    {
      id: "dueDate",
      header: t("checklists.common.dueDate"),
      accessor: (row) => row.dueDate ?? "",
      width: 170,
      cell: (row) =>
        row.dueDate ? (
          <span className={cn("flex items-center gap-2 whitespace-nowrap text-xs font-medium text-ink", row.overdue && "font-semibold text-danger")}>
            <CalendarDays className="size-4 shrink-0 text-ink-3" strokeWidth={1.75} aria-hidden />
            {formatDate(row.dueDate)}
            {row.overdue ? <span className="sr-only">{t("checklists.tasks.overdue")}</span> : null}
          </span>
        ) : (
          <span className="text-xs font-medium text-ink-3">-</span>
        ),
    },
    {
      id: "bot",
      header: t("checklists.tasks.column.bot"),
      accessor: (row) => (row.notified ? 1 : 0),
      width: 150,
      cell: (row) =>
        row.completed ? null : (
          <span title={t("checklists.tasks.bot.hint")} className={cn("text-xs font-medium", row.notified ? "text-ink-2" : "text-warn")}>
            {row.notified ? t("checklists.tasks.bot.told") : t("checklists.tasks.bot.notTold")}
          </span>
        ),
    },
    {
      id: "by",
      header: t("checklists.tasks.column.by"),
      accessor: (row) => row.createdByAgent || row.createdBy,
      width: 170,
      cell: (row) => (
        <span className="text-xs font-medium text-ink-2">{row.createdByAgent ? `${row.createdByAgent} (${taskSourceLabel("agent")})` : row.createdBy || t("checklists.tasks.template")}</span>
      ),
    },
  ];

  return (
    <DataTable
      columns={columns}
      data={rows}
      loading={loading}
      defaultPageSize={20}
      pageSizeOptions={[20, 50, 100]}
      defaultSort={{ id: "dueDate", desc: false }}
      onRowClick={onRowClick}
      entityLabel={t("common.pagination.entries")}
      minWidth={1100}
      aria-label={t("checklists.tasks.tableAria")}
      empty={empty}
    />
  );
}
