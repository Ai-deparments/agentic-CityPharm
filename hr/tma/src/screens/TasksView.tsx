// «Vazifalar» (03.12): one's own tasks — from a hire, a dismissal, a probation, HR or an HR agent — with «Bajarildi»,
// the same as the button in the bot and the checkbox on the cabinet's page. The server answers only one's own tasks
// (documents/tma_tasks.py: Telegram initData → the staff list's employee); an overdue one is the server's word.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Check, CheckCircle2, ListChecks, UserRound } from "lucide-react";
import { api, ApiError, keys } from "@/api/client";
import type { Task, Tasks, TaskSource } from "@/api/types";
import { SectionTitle } from "@/components/bits";
import { useToast } from "@/components/toast";
import { Button, Card, EmptyState, ErrorState, Pill, SkeletonCards, type Tone } from "@/components/ui";
import { t, tEnum } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";

const sourceTone: Record<TaskSource, Tone> = { onboarding: "success", offboarding: "neutral", probation: "info", manual: "neutral", agent: "info" };

/** The open tasks' count for the tab's badge (shares the query with the screen). */
export function useMyTasks() {
  return useQuery({ queryKey: keys.tasks, queryFn: api.tasks, refetchInterval: 120_000 });
}

export function TasksView() {
  const query = useMyTasks();
  if (query.isError) return <ErrorState onRetry={() => void query.refetch()} />;
  if (!query.data) return <SkeletonCards count={3} />;
  const { open, done } = query.data;
  const overdue = open.filter((task) => task.overdue).length;

  return (
    <>
      <SectionTitle aside={overdue > 0 ? <Pill tone="danger">{t("tasks.overdueCount", { n: overdue })}</Pill> : undefined}>
        {t("tasks.open")}
      </SectionTitle>
      {open.length === 0 ? (
        <EmptyState icon={<ListChecks size={28} aria-hidden />} text={t("tasks.none")} />
      ) : (
        <div className="flex flex-col gap-2.5">
          {open.map((task) => <OpenCard key={task.id} task={task} />)}
        </div>
      )}
      {done.length > 0 && (
        <>
          <SectionTitle>{t("tasks.done")}</SectionTitle>
          <div className="flex flex-col gap-2">
            {done.map((task) => <DoneCard key={task.id} task={task} />)}
          </div>
        </>
      )}
    </>
  );
}

function Source({ task }: { task: Task }) {
  return <Pill tone={sourceTone[task.source] ?? "neutral"}>{tEnum("tasks.source", task.source)}</Pill>;
}

/** Who gave it: a person's name, an agent's — nothing for a template's task. */
const giver = (task: Task) => task.createdBy || task.createdByAgent;

function OpenCard({ task }: { task: Task }) {
  const client = useQueryClient();
  const toast = useToast();
  const done = useMutation({
    mutationFn: () => api.taskDone(task.id),
    onSuccess: (row) => {
      client.setQueryData<Tasks>(keys.tasks, (old) =>
        old ? { open: old.open.filter((x) => x.id !== task.id), done: [{ ...task, ...row }, ...old.done] } : old,
      );
      toast(t("tasks.marked"));
      void client.invalidateQueries({ queryKey: keys.tasks });
    },
    onError: (e: unknown) => {
      toast(e instanceof ApiError ? e.message : String(e), "error");
      void client.invalidateQueries({ queryKey: keys.tasks });
    },
  });
  const from = giver(task);

  return (
    <Card className={cn("animate-item", task.overdue && "ring-1 ring-danger/40")}>
      <div className="flex items-center gap-2">
        <Source task={task} />
        {task.overdue && <Pill tone="danger">{t("tasks.overdue")}</Pill>}
      </div>
      <p className="mt-2 text-[15px] font-bold leading-5">{task.name}</p>
      {task.description && <p className="mt-1 whitespace-pre-line text-[13px] text-ink-2">{task.description}</p>}
      <div className="mt-2 flex flex-col gap-1 text-[13px]">
        <p className={cn("flex items-center gap-1.5 font-semibold tabular-nums", task.overdue ? "text-danger" : "text-ink-2")}>
          <CalendarClock size={15} aria-hidden />
          {task.dueDate ? t("tasks.due", { date: formatDate(task.dueDate) }) : t("tasks.noDue")}
        </p>
        {task.aboutName && task.aboutName !== task.assigneeName && (
          <p className="flex items-center gap-1.5 text-ink-2"><UserRound size={15} aria-hidden />{t("tasks.about", { name: task.aboutName })}</p>
        )}
        {from && <p className="text-ink-3">{t("tasks.from", { name: from })}</p>}
      </div>
      <Button className="mt-3 h-12" pending={done.isPending} onClick={() => done.mutate()}>
        <Check size={18} aria-hidden />
        {t("tasks.markDone")}
      </Button>
    </Card>
  );
}

function DoneCard({ task }: { task: Task }) {
  return (
    <Card className="flex items-start gap-3">
      <CheckCircle2 size={20} className="mt-0.5 shrink-0 text-brand" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="text-[14px] font-semibold text-ink-2 line-through decoration-ink-3/60">{task.name}</p>
        <p className="mt-0.5 text-[12px] text-ink-3">
          {tEnum("tasks.source", task.source)}
          {task.completedAt && ` · ${t("tasks.doneAt", { date: formatDate(task.completedAt) })}`}
        </p>
      </div>
    </Card>
  );
}
