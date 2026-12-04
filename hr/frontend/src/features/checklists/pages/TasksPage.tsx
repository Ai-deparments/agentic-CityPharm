// Nazorat roʻyxati → Barcha vazifalar (HR, hr.checklists.view): every task of the company in one list — onboarding,
// probation, offboarding, given by hand or by an agent — with filters (source, state incl. the archive, to whom) and the
// counts on top. A click opens the task's panel (?task=<id>, a link to share); checkboxes select, and while something
// is selected a bar of actions takes the filters' place (one request for all, then «Bekor qilish» for ~6 s).
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { Keyboard, Plus } from "lucide-react";
import { useT } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { SearchInput } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select } from "@/components/ui/select";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { StatCard } from "@/components/shared/stat-card";
import { useCan } from "@/app/use-nav";
import { EmployeePicker } from "../components/EmployeePicker";
import { NewTaskDrawer } from "../components/NewTaskDrawer";
import { TaskBulkBar } from "../components/TaskBulkBar";
import { TaskListView } from "../components/TaskListView";
import { TaskPanel } from "../components/TaskPanel";
import { useTaskActions } from "../components/task-actions";
import { useTasks } from "../api/hooks";
import type { BulkInput, TaskFilters, TaskState } from "../api/checklists-api";
import { TASK_SOURCES, taskSourceLabel, type TaskSource } from "../data/types";

const STATES: readonly TaskState[] = ["open", "overdue", "done", "all", "archived"];

function KeysHelp({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const t = useT();
  const keys: [string, string][] = [
    ["↑ ↓", t("checklists.tasks.keys.move")],
    ["Space", t("checklists.tasks.keys.select")],
    ["Shift + click", t("checklists.tasks.keys.range")],
    ["Enter", t("checklists.tasks.keys.openTask")],
    ["e", t("checklists.tasks.keys.done")],
    ["a", t("checklists.tasks.keys.archive")],
    ["Esc", t("checklists.tasks.keys.clear")],
  ];
  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={t("checklists.tasks.keys.open")}
          title={t("checklists.tasks.keys.open")}
          className="hidden size-14 shrink-0 place-items-center rounded-control border border-line text-ink-2 outline-none transition-colors duration-150 hover:border-line-strong hover:text-ink focus-visible:shadow-focus lg:grid"
        >
          <Keyboard className="size-5" strokeWidth={1.75} />
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[340px] max-w-[calc(100vw-32px)]">
        <p className="mb-3 text-sm font-bold text-ink">{t("checklists.tasks.keys.title")}</p>
        <dl className="flex flex-col gap-2">
          {keys.map(([key, what]) => (
            <div key={key} className="flex items-center justify-between gap-4">
              <dd className="text-xs font-medium text-ink-2">{what}</dd>
              <dt>
                <kbd className="whitespace-nowrap rounded-[6px] border border-line-strong bg-subtle px-2 py-0.5 font-mono text-[11px] font-semibold text-ink">{key}</kbd>
              </dt>
            </div>
          ))}
        </dl>
        <p className="mt-4 border-t border-line pt-3 text-xs font-medium leading-5 text-ink-2">{t("checklists.tasks.keys.swipe")}</p>
      </PopoverContent>
    </Popover>
  );
}

export function TasksPage() {
  const t = useT();
  const canEdit = useCan()("hr.checklists.edit");
  const [params, setParams] = useSearchParams();
  const [source, setSource] = useState<TaskSource | "">("");
  const [state, setState] = useState<TaskState>("open");
  const [assignee, setAssignee] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [help, setHelp] = useState(false);
  const filters = useMemo<TaskFilters>(() => ({ source, state, assignee: assignee ?? "", q }), [source, state, assignee, q]);
  const { data, isLoading, isError, refetch } = useTasks(filters);
  const actions = useTaskActions();
  const rows = useMemo(() => data?.items ?? [], [data]);
  const openId = params.get("task");

  // a new filter is a new list: the choice does not carry over; rows that left the list leave the choice
  useEffect(() => setSelected(new Set()), [filters]);
  useEffect(() => {
    setSelected((current) => {
      const present = new Set(rows.map((r) => r.id));
      const kept = [...current].filter((id) => present.has(id));
      return kept.length === current.size ? current : new Set(kept);
    });
  }, [rows]);

  const open = (id: string) =>
    setParams((p) => {
      p.set("task", id);
      return p;
    });
  const close = () =>
    setParams((p) => {
      p.delete("task");
      return p;
    });
  const act = (ids: string[], input: Omit<BulkInput, "ids">, after?: () => void) => actions.run({ ...input, ids }, after);

  const sourceOptions = [{ value: "" as const, label: t("checklists.tasks.filter.allSources") }, ...TASK_SOURCES.map((value) => ({ value, label: taskSourceLabel(value) }))];
  const stateOptions = STATES.map((value) => ({ value, label: t(`checklists.tasks.state.${value}`) }));
  const summary = data?.summary;
  const chosen = rows.filter((r) => selected.has(r.id));

  return (
    <Page>
      <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
        <StatCard title={t("checklists.tasks.summary.open")} value={summary?.open ?? 0} loading={isLoading} />
        <StatCard title={t("checklists.tasks.summary.overdue")} value={summary?.overdue ?? 0} info={t("checklists.tasks.bot.hint")} loading={isLoading} />
        <StatCard title={t("checklists.tasks.summary.doneWeek")} value={summary?.doneWeek ?? 0} loading={isLoading} />
      </div>
      <Card className="flex min-w-0 flex-col gap-6">
        <PageHeader
          title={t("checklists.tasks.title")}
          subtitle={t("checklists.tasks.subtitle")}
          actions={
            <span className="flex items-center gap-3">
              <KeysHelp open={help} onOpenChange={setHelp} />
              {canEdit ? (
                <Button leadingIcon={<Plus />} onClick={() => setCreating(true)}>
                  {t("checklists.tasks.new")}
                </Button>
              ) : null}
            </span>
          }
        />
        {chosen.length > 0 ? (
          <TaskBulkBar rows={chosen} canEdit={canEdit} pending={actions.pending} onClear={() => setSelected(new Set())} onAct={(input) => act([...selected], input, () => setSelected(new Set()))} />
        ) : (
          <div className="flex flex-wrap items-center gap-4">
            <Select aria-label={t("checklists.tasks.filter.source")} options={sourceOptions} value={source} onValueChange={setSource} className="w-full sm:w-[200px]" />
            <Select aria-label={t("checklists.tasks.filter.state")} options={stateOptions} value={state} onValueChange={setState} className="w-full sm:w-[180px]" />
            <EmployeePicker value={assignee} onChange={setAssignee} placeholder={t("checklists.tasks.filter.assignee")} className="w-full sm:w-[260px]" />
            <SearchInput placeholder={t("checklists.common.searchPlaceholder")} value={q} onValueChange={setQ} wrapperClassName="w-full sm:w-[300px] max-w-full" />
          </div>
        )}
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
          <TaskListView
            rows={rows}
            loading={isLoading}
            canEdit={canEdit}
            selected={selected}
            onSelectedChange={setSelected}
            onOpen={(row) => open(row.id)}
            onAct={(ids, input) => act(ids, input, () => setSelected((s) => new Set([...s].filter((id) => !ids.includes(id)))))}
            onHelp={() => setHelp(true)}
            empty={<EmptyState size="sm" title={t("checklists.tasks.empty.title")} description={t("checklists.tasks.empty.description")} />}
          />
        )}
      </Card>
      <NewTaskDrawer open={creating} onOpenChange={setCreating} />
      <TaskPanel taskId={openId} onClose={close} />
    </Page>
  );
}
