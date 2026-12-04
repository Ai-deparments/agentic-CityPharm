// /materiallar/darslar: lessons assigned to people or a department, taught by the onboarding agent in the bot, then a
// test; the score is the server's (computed by code, never by the model). A person's score is shown only to HR roles:
// the server answers only for the people this account sees (own team for a manager, nobody else's for an employee).
import { useMemo, useState } from "react";
import { Ban, Eye, Plus, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { Badge, Button, Card, CardHeader, Checkbox, Field, IconButton, Input, Modal, SegmentedControl, Select } from "@/components/ui";
import { ConfirmDialog, DataTable, EmptyState, Page, PageHeader, StatCard, type DataTableColumn } from "@/components/shared";
import { useCan } from "@/app/use-nav";
import {
  useAssignLesson,
  useCancelLesson,
  useLessonDetail,
  useLessonOptions,
  useLessons,
  useLessonSummary,
  useReassignLesson,
  type DepartmentSummary,
  type LessonRow,
} from "./api";
import { errorText, formatDate, formatMinutes, LangSwitch, LessonStatusBadge } from "./common";
import { label, useTx, type Tx } from "./texts";
import { DarslarCard } from "@/features/grafik/cards";

const STATUSES = ["waiting", "active", "testing", "done", "cancelled"] as const;

export function LessonsPage() {
  const tx = useTx();
  const can = useCan();
  const editable = can("hr.checklists.edit");
  const [status, setStatus] = useState("");
  const [assigning, setAssigning] = useState(false);
  const [detailId, setDetailId] = useState<number | null>(null);
  const [cancelling, setCancelling] = useState<LessonRow | null>(null);

  const list = useLessons(status);
  const summary = useLessonSummary();
  const reassign = useReassignLesson();
  const cancel = useCancelLesson();

  const totals = useMemo(() => {
    const t = { people: 0, learning: 0, passed: 0, weak: 0 };
    for (const d of summary.data?.departments ?? []) {
      t.people += d.people;
      t.learning += d.waiting + d.active + d.testing;
      t.passed += d.passed;
      t.weak += d.weak;
    }
    return t;
  }, [summary.data]);

  const doReassign = (row: LessonRow) =>
    reassign.mutate(row.id, {
      onSuccess: (out) => {
        if (out.created.length) toast.success(tx("lessons.reassigned"));
        else toast.warning(tx("lessons.assign.skipped", { n: out.skipped.length }));
      },
      onError: (err) => toast.error(tx("common.error"), { description: errorText(tx, err) }),
    });

  const columns: DataTableColumn<LessonRow>[] = [
    {
      id: "person",
      header: tx("lessons.col.person"),
      accessor: (r) => r.employee.name,
      minWidth: 200,
      cell: (r) => (
        <div className="flex min-w-0 flex-col">
          <span className="truncate font-semibold text-ink">{r.employee.name}</span>
          <span className="truncate text-xs text-ink-2">
            {[r.employee.department ?? tx("lessons.dept.none"), r.employee.jobTitle].filter(Boolean).join(" · ")}
          </span>
        </div>
      ),
    },
    {
      id: "lesson",
      header: tx("lessons.col.lesson"),
      accessor: "title",
      cell: (r) => (
        <div className="flex min-w-0 flex-col">
          <span className="truncate text-ink">{r.title}</span>
          <span className="text-xs text-ink-2">{formatMinutes(tx, r.durationMinutes)}</span>
        </div>
      ),
    },
    { id: "status", header: tx("lessons.col.status"), accessor: "status", cell: (r) => <LessonStatusBadge row={r} /> },
    {
      id: "score",
      header: tx("lessons.col.score"),
      accessor: (r) => r.score ?? -1,
      align: "right",
      cell: (r) =>
        r.score === null ? (
          r.questions ? <span className="text-ink-2">{`${r.answered}/${r.questions}`}</span> : "—"
        ) : (
          <span className={r.weak ? "font-bold text-danger" : "font-bold text-ink"}>{r.score}</span>
        ),
    },
    { id: "attempt", header: tx("lessons.col.attempt"), accessor: "attempt", align: "center" },
    { id: "assigned", header: tx("lessons.col.assigned"), accessor: "assignedAt", cell: (r) => formatDate(r.assignedAt, true) },
    {
      id: "actions",
      header: "",
      width: 132,
      cell: (r) => (
        <div className="flex justify-end gap-2">
          <IconButton aria-label={tx("action.details")} tone="view" variant="soft" size="sm" onClick={() => setDetailId(r.id)}>
            <Eye />
          </IconButton>
          {editable && (r.status === "done" || r.status === "cancelled") ? (
            <IconButton aria-label={tx("action.reassign")} tone="edit" variant="soft" size="sm" onClick={() => doReassign(r)}>
              <RotateCcw />
            </IconButton>
          ) : null}
          {editable && (r.status === "waiting" || r.status === "active" || r.status === "testing") ? (
            <IconButton aria-label={tx("action.cancel")} tone="delete" variant="soft" size="sm" onClick={() => setCancelling(r)}>
              <Ban />
            </IconButton>
          ) : null}
        </div>
      ),
    },
  ];

  const deptColumns: DataTableColumn<DepartmentSummary>[] = [
    { id: "dept", header: tx("lessons.dept.col.department"), accessor: (d) => d.department ?? "", cell: (d) => d.department ?? tx("lessons.dept.none") },
    { id: "people", header: tx("lessons.dept.col.people"), accessor: "people", align: "right" },
    { id: "progress", header: tx("lessons.dept.col.progress"), accessor: (d) => d.waiting + d.active + d.testing, align: "right" },
    { id: "passed", header: tx("lessons.dept.col.passed"), accessor: "passed", align: "right" },
    {
      id: "weak",
      header: tx("lessons.dept.col.weak"),
      accessor: "weak",
      align: "right",
      cell: (d) => (d.weak ? <Badge tone="danger">{d.weak}</Badge> : "0"),
    },
    { id: "avg", header: tx("lessons.dept.col.avg"), accessor: (d) => d.avgScore ?? -1, align: "right", cell: (d) => (d.avgScore === null ? "—" : d.avgScore) },
  ];

  const statusOptions = [
    { value: "", label: tx("lessons.filter.all") },
    { value: "weak", label: tx("lessons.filter.weak") },
    ...STATUSES.map((value) => ({ value, label: label(tx, "status", value) })),
  ];

  return (
    <Page>
      <PageHeader
        title={tx("lessons.title")}
        subtitle={tx("lessons.subtitle")}
        actions={
          <>
            <LangSwitch />
            {editable ? (
              <Button leadingIcon={<Plus />} onClick={() => setAssigning(true)}>
                {tx("lessons.assign.title")}
              </Button>
            ) : null}
          </>
        }
      />
      <DarslarCard href="" />

      <div className="grid grid-cols-2 gap-6 xl:grid-cols-4">
        <StatCard title={tx("lessons.stat.people")} value={totals.people} loading={summary.isLoading} />
        <StatCard title={tx("lessons.stat.learning")} value={totals.learning} loading={summary.isLoading} />
        <StatCard title={tx("lessons.stat.passed")} value={totals.passed} loading={summary.isLoading} />
        <StatCard title={tx("lessons.stat.weak")} value={totals.weak} loading={summary.isLoading} />
      </div>

      <Card className="flex flex-col gap-6" padding="lg">
        <CardHeader title={tx("lessons.dept.title")} />
        <DataTable
          columns={deptColumns}
          data={summary.data?.departments ?? []}
          loading={summary.isLoading}
          getRowId={(d) => String(d.departmentId ?? 0)}
          footer="none"
          empty={<EmptyState title={tx("lessons.list.empty")} />}
        />
      </Card>

      <Card className="flex flex-col gap-6" padding="lg">
        <CardHeader
          title={tx("lessons.list.title")}
          actions={<Select aria-label={tx("lessons.col.status")} options={statusOptions} value={status} onValueChange={setStatus} className="w-[220px]" />}
        />
        {list.isError ? (
          <EmptyState framed title={tx("common.error")} description={errorText(tx, list.error)} />
        ) : (
          <DataTable
            columns={columns}
            data={list.data?.items ?? []}
            loading={list.isLoading}
            getRowId={(r) => String(r.id)}
            empty={<EmptyState title={tx("lessons.list.empty")} />}
          />
        )}
      </Card>

      {assigning ? <AssignModal onClose={() => setAssigning(false)} /> : null}
      <DetailModal id={detailId} onClose={() => setDetailId(null)} />
      <ConfirmDialog
        open={cancelling !== null}
        onOpenChange={(open) => !open && setCancelling(null)}
        title={tx("lessons.cancel.title")}
        description={tx("lessons.cancel.body")}
        confirmLabel={tx("action.cancel")}
        cancelLabel={tx("common.close")}
        tone="danger"
        loading={cancel.isPending}
        onConfirm={() => {
          if (!cancelling) return;
          cancel.mutate(cancelling.id, {
            onSuccess: () => {
              toast.success(tx("lessons.cancelled"));
              setCancelling(null);
            },
            onError: (err) => toast.error(tx("common.error"), { description: errorText(tx, err) }),
          });
        }}
      />
    </Page>
  );
}

/** The assign form. `employeeId`: opened from one person's card (the Employees page), that person already chosen —
 * anyone on the staff list, however they came; without Telegram yet the lesson waits and goes once they bind it. */
export function AssignModal({ onClose, employeeId }: { onClose: () => void; employeeId?: number }) {
  const tx = useTx();
  const options = useLessonOptions(true);
  const assign = useAssignLesson();
  const [target, setTarget] = useState<"people" | "department">("people");
  const [source, setSource] = useState<"role" | "files">("role");
  const [picked, setPicked] = useState<number[]>(employeeId ? [employeeId] : []);
  const [department, setDepartment] = useState("");
  const [role, setRole] = useState("");
  const [files, setFiles] = useState<number[]>([]);
  const [hours, setHours] = useState("3");
  const [title, setTitle] = useState("");
  const [search, setSearch] = useState("");

  const data = options.data;
  const people = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data?.employees ?? []).filter((e) => !q || e.name.toLowerCase().includes(q) || (e.department ?? "").toLowerCase().includes(q));
  }, [data, search]);
  const minutes = Math.round(Number(hours.replace(",", ".")) * 60);
  const durationOk = Number.isFinite(minutes) && minutes >= (data?.defaults.min ?? 15) && minutes <= (data?.defaults.max ?? 10080);
  const whoOk = target === "people" ? picked.length > 0 : department !== "";
  const whatOk = source === "role" ? role !== "" : files.length > 0;

  const toggle = (list: number[], id: number) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

  const submit = () => {
    assign.mutate(
      {
        ...(target === "people" ? { employeeIds: picked } : { departmentId: Number(department) }),
        ...(source === "role" ? { role } : { materialIds: files }),
        durationMinutes: minutes,
        title: title.trim() || undefined,
      },
      {
        onSuccess: (out) => {
          if (out.created.length) toast.success(tx("lessons.assign.done", { n: out.created.length }));
          if (out.skipped.length) toast.warning(tx("lessons.assign.skipped", { n: out.skipped.length }));
          if (out.created.length) onClose();
        },
        onError: (err) => toast.error(tx("common.error"), { description: errorText(tx, err) }),
      },
    );
  };

  return (
    <Modal
      open
      onOpenChange={(open) => !open && onClose()}
      title={tx("lessons.assign.title")}
      size="lg"
      showClose
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {tx("common.close")}
          </Button>
          <Button loading={assign.isPending} disabled={!whoOk || !whatOk || !durationOk} onClick={submit}>
            {tx("lessons.assign.submit")}
          </Button>
        </>
      }
    >
      {options.isError ? (
        <EmptyState title={tx("common.error")} description={errorText(tx, options.error)} />
      ) : (
        <div className="flex flex-col gap-5">
          <Field label={tx("lessons.assign.to")}>
            <SegmentedControl
              options={[
                { value: "people", label: tx("lessons.assign.people") },
                { value: "department", label: tx("lessons.assign.department") },
              ]}
              value={target}
              onValueChange={(v) => setTarget(v as "people" | "department")}
            />
          </Field>
          {target === "people" ? (
            <div className="flex flex-col gap-3">
              <Input placeholder={tx("lessons.assign.search")} value={search} onChange={(e) => setSearch(e.target.value)} />
              <div className="max-h-[240px] overflow-y-auto rounded-control border border-line p-3">
                {options.isLoading ? <span className="text-sm text-ink-2">{tx("common.loading")}</span> : null}
                {people.map((e) => (
                  <div key={e.id} className="flex items-center justify-between gap-3 py-1.5">
                    <Checkbox
                      checked={picked.includes(e.id)}
                      disabled={e.openLesson}
                      onCheckedChange={() => setPicked((list) => toggle(list, e.id))}
                      label={`${e.name}${e.department ? ` · ${e.department}` : ""}`}
                    />
                    <span className="flex gap-2">
                      {e.openLesson ? <Badge tone="neutral">{tx("lessons.assign.hasOpen")}</Badge> : null}
                      {!e.telegram ? <Badge tone="warn">{tx("lessons.assign.noTelegram")}</Badge> : null}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <Field label={tx("lessons.assign.department")} required>
              <Select options={(data?.departments ?? []).map((d) => ({ value: String(d.id), label: d.name }))} value={department} onValueChange={setDepartment} />
            </Field>
          )}

          <Field label={tx("lessons.assign.source")}>
            <SegmentedControl
              options={[
                { value: "role", label: tx("lessons.assign.byRole") },
                { value: "files", label: tx("lessons.assign.byFiles") },
              ]}
              value={source}
              onValueChange={(v) => setSource(v as "role" | "files")}
            />
          </Field>
          {source === "role" ? (
            (data?.roles ?? []).length === 0 && !options.isLoading ? (
              <p className="text-sm text-ink-2">{tx("lessons.assign.noRoles")}</p>
            ) : (
              <Field label={tx("lessons.assign.role")} required>
                <Select options={(data?.roles ?? []).map((r) => ({ value: r.role, label: `${r.role} (${r.materials})` }))} value={role} onValueChange={setRole} />
              </Field>
            )
          ) : (
            <div className="max-h-[200px] overflow-y-auto rounded-control border border-line p-3">
              {(data?.materials ?? []).map((m) => (
                <div key={m.id} className="py-1.5">
                  <Checkbox
                    checked={files.includes(m.id)}
                    onCheckedChange={() => setFiles((list) => toggle(list, m.id))}
                    label={`${m.title} · ${label(tx, "kind", m.kind)}${m.role ? ` · ${m.role}` : ""}`}
                  />
                </div>
              ))}
            </div>
          )}

          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <Field label={tx("lessons.assign.duration")} hint={tx("lessons.assign.durationHint")} error={hours && !durationOk ? tx("lessons.assign.durationHint") : undefined}>
              <Input type="number" min={0.25} max={168} step={0.25} value={hours} onChange={(e) => setHours(e.target.value)} />
            </Field>
            <Field label={tx("lessons.assign.lessonTitle")}>
              <Input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
            </Field>
          </div>
        </div>
      )}
    </Modal>
  );
}

function DetailModal({ id, onClose }: { id: number | null; onClose: () => void }) {
  const tx = useTx();
  const { data, isLoading, isError, error } = useLessonDetail(id);
  return (
    <Modal open={id !== null} onOpenChange={(open) => !open && onClose()} title={data ? `${data.employee.name} — ${data.title}` : tx("common.loading")} size="xl" showClose>
      {isError ? (
        <EmptyState title={tx("common.error")} description={errorText(tx, error)} />
      ) : isLoading || !data ? (
        <span className="text-sm text-ink-2">{tx("common.loading")}</span>
      ) : (
        <div className="flex flex-col gap-6">
          <div className="flex flex-wrap items-center gap-4">
            <LessonStatusBadge row={data} />
            {data.score !== null ? <span className={data.weak ? "text-2xl font-bold text-danger" : "text-2xl font-bold text-ink"}>{data.score}</span> : null}
            <span className="text-sm text-ink-2">{tx("detail.passScore", { n: data.passScore })}</span>
            <span className="text-sm text-ink-2">{formatMinutes(tx, data.durationMinutes)}</span>
          </div>
          {data.unsent ? <p className="rounded-md bg-warn-soft px-3 py-2 text-sm text-ink">{tx("detail.unsent")}</p> : null}
          <section className="flex flex-col gap-2">
            <h3 className="font-semibold text-ink">{tx("detail.materials")}</h3>
            <ul className="flex flex-col gap-1 text-sm text-ink-2">
              {data.materials.map((m) => (
                <li key={m.id} className={m.active ? "" : "line-through"}>
                  {m.title} · {label(tx, "kind", m.kind)}
                </li>
              ))}
            </ul>
          </section>
          {data.items.length ? (
            <section className="flex flex-col gap-4">
              <h3 className="font-semibold text-ink">{tx("detail.questions")}</h3>
              {!data.referencesShown ? <p className="text-xs text-ink-2">{tx("detail.referenceHidden")}</p> : null}
              {data.items.map((q) => (
                <QuestionCard key={q.seq} tx={tx} q={q} />
              ))}
            </section>
          ) : null}
        </div>
      )}
    </Modal>
  );
}

function QuestionCard({ tx, q }: { tx: Tx; q: NonNullable<ReturnType<typeof useLessonDetail>["data"]>["items"][number] }) {
  const tone = q.verdict === "correct" ? "success" : q.verdict === "partial" ? "warn" : q.verdict === "wrong" ? "danger" : "neutral";
  return (
    <div className="flex flex-col gap-2 rounded-control border border-line p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="info">{label(tx, "kind", q.kind)}</Badge>
        {q.verdict ? <Badge tone={tone}>{label(tx, "verdict", q.verdict)}</Badge> : null}
        {q.points !== null ? <span className="text-xs text-ink-2">{tx("detail.points", { p: q.points })}</span> : null}
      </div>
      {/* Plain text only: what the model wrote and what the person answered are never HTML. */}
      <p className="whitespace-pre-wrap text-sm text-ink">{q.text}</p>
      <p className="whitespace-pre-wrap text-sm text-ink-2">
        <b>{tx("detail.answer")}:</b> {q.answer || tx("detail.noAnswer")}
      </p>
      {q.feedback ? <p className="whitespace-pre-wrap text-xs text-ink-2">{q.feedback}</p> : null}
      {q.reference ? (
        <details className="text-xs text-ink-2">
          <summary className="cursor-pointer">{tx("detail.reference")}</summary>
          <p className="mt-1 whitespace-pre-wrap">{q.reference}</p>
        </details>
      ) : null}
    </div>
  );
}
