// One task, opened from the list (its address: /checklist/tasks?task=<id>, to share): every field, the bot's side,
// and the journal — who changed what and when, comments. The server decides what the caller may change (`can`):
// HR with the checklists right edits everything, the task's own assignee only its status, anyone else only looks.
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { BellRing, Check } from "lucide-react";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatDate, formatDateTime } from "@/lib/format";
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { RichTextContent, RichTextEditor } from "@/components/shared/rich-text-editor";
import { EmployeePicker } from "./EmployeePicker";
import { useTaskActions } from "./task-actions";
import { useCommentTask, useEditTask, useTask, useUndoBatch } from "../api/hooks";
import type { TaskEditInput } from "../api/checklists-api";
import { taskSourceLabel, type TaskDetail, type TaskEvent, type TaskSource, type TaskStatus } from "../data/types";

const SOURCE_TONE: Record<TaskSource, BadgeTone> = { onboarding: "success", probation: "info", offboarding: "orange", manual: "neutral", agent: "violet" };
const STATUSES: readonly TaskStatus[] = ["open", "done", "archived"];

interface Form {
  name: string;
  description: string;
  assigneeId: string | null;
  aboutId: string | null;
  dueDate: string | null;
  status: TaskStatus;
}

const formOf = (d: TaskDetail): Form => ({
  name: d.task.name,
  description: d.task.description,
  assigneeId: d.task.assigneeId,
  aboutId: d.task.runEmployeeId,
  dueDate: d.task.dueDate || null,
  status: d.task.status,
});

function changes(form: Form, base: Form): TaskEditInput {
  const out: TaskEditInput = {};
  if (form.name.trim() !== base.name) out.name = form.name.trim();
  if (form.description !== base.description) out.description = form.description;
  if (form.assigneeId && form.assigneeId !== base.assigneeId) out.assigneeId = form.assigneeId;
  if (form.aboutId && form.aboutId !== base.aboutId) out.aboutId = form.aboutId;
  if (form.dueDate !== base.dueDate) out.dueDate = form.dueDate;
  if (form.status !== base.status) out.status = form.status;
  return out;
}

function Meta({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <dt className="text-xs font-medium text-ink-3">{label}</dt>
      <dd className="min-w-0 text-sm font-semibold text-ink">{children}</dd>
    </div>
  );
}

function History({ events }: { events: TaskEvent[] }) {
  const t = useT();
  const value = (field: string, v: string | null) => {
    if (!v) return t("checklists.tasks.panel.empty");
    if (field === "status") return t(`checklists.tasks.panel.status.${v as TaskStatus}`);
    if (field === "due") return formatDate(v);
    return v;
  };
  if (events.length === 0) return <p className="text-xs font-medium text-ink-3">{t("checklists.tasks.panel.history.empty")}</p>;
  return (
    <ol className="flex flex-col">
      {events.map((e) => (
        <li key={e.id} className={cn("flex flex-col gap-1.5 border-l-2 border-line py-2.5 pl-4", e.undone && "opacity-60")}>
          <p className="text-xs font-medium text-ink-2">
            <span className="font-bold text-ink">{e.by || t("checklists.tasks.panel.system")}</span>{" "}
            {t(`checklists.tasks.panel.ev.${e.kind}` as "checklists.tasks.panel.ev.edit")}
            <span className="text-ink-3"> · {formatDateTime(e.at)}</span>
            {e.undone ? <span className="text-ink-3"> · {t("checklists.tasks.panel.ev.undone")}</span> : null}
          </p>
          {e.kind === "comment" && e.text ? <p className="w-fit max-w-full whitespace-pre-wrap break-words rounded-control bg-subtle px-3 py-2 text-sm font-medium text-ink">{e.text}</p> : null}
          {e.lines.map((line, i) =>
            line.field === "description" || line.field === "remind" ? (
              <p key={i} className="text-xs font-medium text-ink-2">
                {t(`checklists.tasks.panel.line.${line.field}`)}
              </p>
            ) : (
              <p key={i} className="break-words text-xs font-medium text-ink-2">
                <span className="text-ink-3">{t(`checklists.tasks.panel.${line.field}`)}:</span> {value(line.field, line.before)} → <span className="font-semibold text-ink">{value(line.field, line.after)}</span>
              </p>
            ),
          )}
        </li>
      ))}
    </ol>
  );
}

function PanelBody({ detail, onSaved, onState }: { detail: TaskDetail; onSaved: (d: TaskDetail, batch: string) => void; onState: (s: { dirty: boolean; saving: boolean }) => void }) {
  const t = useT();
  const { task, can } = detail;
  const [base, setBase] = useState<Form>(() => formOf(detail));
  const [form, setForm] = useState<Form>(base);
  const [comment, setComment] = useState("");
  const edit = useEditTask();
  const commentTask = useCommentTask();
  const actions = useTaskActions();
  const patch = changes(form, base);
  const dirty = Object.keys(patch).length > 0;
  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm((f) => ({ ...f, [key]: value }));
  useEffect(() => onState({ dirty, saving: edit.isPending }), [dirty, edit.isPending, onState]);

  const save = () => {
    if (!dirty) return;
    edit.mutate(
      { id: task.id, input: patch },
      {
        onSuccess: (out) => {
          const next = formOf(out);
          setBase(next);
          setForm(next);
          onSaved(out, out.batch);         // «Saqlandi · Bekor qilish» in the panel's footer: a toast under an open panel cannot be clicked
        },
        onError: () => toast.error(t("checklists.tasks.toast.saveError")),
      },
    );
  };
  const send = () => {
    const text = comment.trim();
    if (!text) return;
    commentTask.mutate({ id: task.id, text }, { onSuccess: () => setComment(""), onError: () => toast.error(t("checklists.tasks.toast.commentError")) });
  };

  const lastReminder = [task.remindedBefore, task.remindedDue].filter(Boolean).sort().at(-1) ?? null;
  const statusOptions = STATUSES.map((value) => ({
    value,
    label: t(`checklists.tasks.panel.status.${value}`),
    disabled:
      value !== form.status &&
      (!can.status || ((value === "archived" || form.status === "archived") && !can.edit) || (value === "archived" && !can.archive)),
  }));

  return (
    <form
      id="task-panel-form"
      className="flex flex-col gap-8"
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      {!can.edit ? <p className="rounded-sm bg-subtle px-4 py-3 text-xs font-medium text-ink-2">{can.status ? t("checklists.tasks.panel.ownOnly") : t("checklists.tasks.panel.readOnly")}</p> : null}

      <div className="flex flex-col gap-6">
        <Field label={t("checklists.tasks.panel.name")}>
          <Input value={form.name} onChange={(event) => set("name", event.target.value)} maxLength={300} disabled={!can.edit} />
        </Field>
        <Field label={t("checklists.tasks.panel.status")}>
          <SegmentedControl aria-label={t("checklists.tasks.panel.status")} options={statusOptions} value={form.status} onValueChange={(value) => set("status", value)} className="max-w-full" />
        </Field>
        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
          <Field label={t("checklists.tasks.panel.assignee")}>
            <EmployeePicker value={form.assigneeId} onChange={(id) => set("assigneeId", id)} disabled={!can.edit} placeholder={t("checklists.taskForm.searchEmployee")} />
          </Field>
          <Field label={t("checklists.tasks.panel.about")} hint={!can.about && can.edit ? t("checklists.tasks.panel.aboutLocked") : undefined}>
            <EmployeePicker value={form.aboutId} onChange={(id) => set("aboutId", id)} disabled={!can.about} placeholder={t("checklists.taskForm.searchEmployee")} />
          </Field>
          <Field label={t("checklists.tasks.panel.due")}>
            <DatePicker value={form.dueDate} onChange={(value) => set("dueDate", value)} disabled={!can.edit} />
          </Field>
          <dl className="grid grid-cols-2 gap-4 sm:pt-1">
            <Meta label={t("checklists.tasks.panel.source")}>
              <Badge tone={SOURCE_TONE[task.source]} caps={false}>
                {taskSourceLabel(task.source)}
              </Badge>
            </Meta>
            <Meta label={t("checklists.tasks.panel.givenBy")}>
              <span className="block truncate">{task.createdByAgent || task.createdBy || t("checklists.tasks.template")}</span>
            </Meta>
            <Meta label={t("checklists.tasks.panel.createdAt")}>{task.createdAt ? formatDateTime(task.createdAt) : "—"}</Meta>
            {task.completedAt ? <Meta label={t("checklists.tasks.panel.completedAt")}>{formatDate(task.completedAt)}</Meta> : null}
          </dl>
        </div>
        <Field label={t("checklists.tasks.panel.description")}>
          {can.edit ? (
            <RichTextEditor value={form.description} onChange={(html) => set("description", html)} minHeight={120} />
          ) : form.description ? (
            <RichTextContent html={form.description} className="text-sm! font-medium leading-6 text-ink" />
          ) : (
            <p className="text-xs font-medium text-ink-3">{t("checklists.common.noDescriptionDot")}</p>
          )}
        </Field>
      </div>

      <section className="flex flex-col gap-3 rounded-card border border-line p-5" aria-labelledby="task-bot">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 id="task-bot" className="text-sm font-bold text-ink">
            {t("checklists.tasks.panel.bot")}
          </h3>
          {can.edit && task.status === "open" ? (
            <Button type="button" size="sm" variant="outline" leadingIcon={<BellRing />} disabled={task.remindAsked || actions.pending} onClick={() => actions.run({ action: "remind", ids: [task.id] })}>
              {t("checklists.tasks.panel.bot.remindNow")}
            </Button>
          ) : null}
        </div>
        {task.status !== "open" ? (
          <p className="text-xs font-medium text-ink-2">{t("checklists.tasks.panel.bot.closed")}</p>
        ) : (
          <ul className="flex flex-col gap-1.5 text-xs font-medium text-ink-2">
            <li className={cn(!task.notifiedAt && "text-warn")}>{task.notifiedAt ? t("checklists.tasks.panel.bot.told", { at: formatDateTime(task.notifiedAt) }) : t("checklists.tasks.panel.bot.notTold")}</li>
            <li>{t("checklists.tasks.panel.bot.schedule")}</li>
            {lastReminder ? <li>{t("checklists.tasks.panel.bot.reminded", { date: formatDate(lastReminder) })}</li> : null}
            {task.remindAsked ? <li className="font-semibold text-ink">{t("checklists.tasks.panel.bot.asked")}</li> : null}
          </ul>
        )}
      </section>

      <section className="flex flex-col gap-4" aria-labelledby="task-history">
        <h3 id="task-history" className="text-sm font-bold text-ink">
          {t("checklists.tasks.panel.history")}
        </h3>
        {can.comment ? (
          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <Textarea
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              placeholder={t("checklists.tasks.panel.comment.placeholder")}
              rows={2}
              maxLength={2000}
              className="min-h-[72px] flex-1"
              onKeyDown={(event) => {
                if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                  event.preventDefault();
                  send();
                }
              }}
            />
            <Button type="button" size="md" variant="secondary" loading={commentTask.isPending} disabled={!comment.trim()} onClick={send}>
              {t("checklists.tasks.panel.comment.send")}
            </Button>
          </div>
        ) : null}
        <History events={detail.events} />
      </section>
    </form>
  );
}

export interface TaskPanelProps {
  taskId: string | null;
  onClose: () => void;
}

export function TaskPanel({ taskId, onClose }: TaskPanelProps) {
  const t = useT();
  const { data, isLoading, isError, refetch } = useTask(taskId);
  const [state, setState] = useState({ dirty: false, saving: false });
  const [title, setTitle] = useState<string | null>(null);
  const [saved, setSaved] = useState<{ batch: string } | null>(null);
  const [version, setVersion] = useState(0);
  const undo = useUndoBatch();
  useEffect(() => {
    setTitle(null);
    setSaved(null);
    setState({ dirty: false, saving: false });
  }, [taskId]);
  useEffect(() => {
    if (!saved) return;
    const timer = window.setTimeout(() => setSaved(null), 6000);
    return () => window.clearTimeout(timer);
  }, [saved]);
  const undoSave = (batch: string) =>
    undo.mutate(batch, {
      onSuccess: async (out) => {
        setSaved(null);
        if (out.done === 0) {
          toast.error(t("checklists.tasks.toast.undoError"));
          return;
        }
        await refetch();
        setTitle(null);
        setVersion((v) => v + 1);                   // the form starts again from what the server has now
      },
      onError: () => toast.error(t("checklists.tasks.toast.undoError")),
    });
  const can = data?.can;
  const shown = data && data.task.id === taskId ? data : null;

  return (
    <Drawer
      open={Boolean(taskId)}
      onOpenChange={(open) => !open && onClose()}
      size="lg"
      title={<span className="line-clamp-2 break-words">{title ?? shown?.task.name ?? t("checklists.tasks.panel.title")}</span>}
      footer={
        <>
          {saved ? (
            <span className="mr-auto flex items-center gap-3 self-center text-sm font-semibold text-ink" role="status">
              <Check className="size-4 text-[var(--hr-ok)]" strokeWidth={2.5} aria-hidden />
              {t("checklists.tasks.toast.saved")}
              {saved.batch ? (
                <button type="button" className="font-bold text-brand underline-offset-4 hover:underline" disabled={undo.isPending} onClick={() => undoSave(saved.batch)}>
                  {t("checklists.tasks.toast.undo")}
                </button>
              ) : null}
            </span>
          ) : null}
          <Button type="button" variant="secondary" onClick={onClose}>
            {t("common.action.close")}
          </Button>
          {can && (can.edit || can.status) ? (
            <Button type="submit" form="task-panel-form" loading={state.saving} disabled={!state.dirty}>
              {t("common.action.save")}
            </Button>
          ) : null}
        </>
      }
    >
      {isError ? (
        <p className="text-sm font-medium text-ink-2">{t("checklists.tasks.panel.notFound")}</p>
      ) : isLoading || !shown ? (
        <div className="flex flex-col gap-6">
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-10 w-2/3" />
          <Skeleton className="h-40 w-full" />
        </div>
      ) : (
        <PanelBody
          key={`${shown.task.id}-${version}`}
          detail={shown}
          onSaved={(d, batch) => {
            setTitle(d.task.name);
            setSaved({ batch });
          }}
          onState={setState}
        />
      )}
    </Drawer>
  );
}
