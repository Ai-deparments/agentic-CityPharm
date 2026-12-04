// HR's waiting requests, two kinds: attendance corrections (approve: the day is rewritten on the server and the sheet
// follows) and leave (03.12, time_off/tma.py; the decision goes to the employee in the bot). Reject needs a note the
// employee sees. Never one's own: the server refuses that. Leave needs hr.time_off.edit — without it (403) that part
// is not shown.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleCheck } from "lucide-react";
import { api, ApiError, keys } from "@/api/client";
import type { Correction, HrLeaveRequest } from "@/api/types";
import { cn } from "@/lib/cn";
import { LeavePill } from "../LeaveView";
import { BottomSheet } from "@/components/BottomSheet";
import { useToast } from "@/components/toast";
import { Button, Card, EmptyState, ErrorState, Field, SkeletonCards, TextArea } from "@/components/ui";
import { t } from "@/i18n";
import { formatDate } from "@/lib/format";
import { askedTimes } from "../RequestsView";

type Part = "attendance" | "leave";

export const useHrLeave = () =>
  useQuery({ queryKey: keys.hrLeave, queryFn: () => api.hrLeave("PENDING"), retry: (n, e) => !(e instanceof ApiError && e.status === 403) && n < 1, refetchInterval: 60_000 });

export function HrRequests() {
  const corrections = useQuery({ queryKey: keys.hrCorrections, queryFn: () => api.hrCorrections("PENDING") });
  const leave = useHrLeave();
  const leaveAllowed = !(leave.error instanceof ApiError && leave.error.status === 403);
  const [part, setPart] = useState<Part>("attendance");
  const shown: Part = leaveAllowed ? part : "attendance";
  const count = (n: number | undefined) => (n ? ` · ${n}` : "");
  return (
    <>
      {leaveAllowed && (
        <div role="tablist" className="mb-3 grid grid-cols-2 gap-1 rounded-control bg-neutral-soft p-1">
          {(["attendance", "leave"] as const).map((p) => (
            <button key={p} type="button" role="tab" aria-selected={shown === p} onClick={() => setPart(p)}
              className={cn("press h-10 rounded-[10px] text-[14px] font-semibold", shown === p ? "bg-surface text-ink shadow-card" : "text-ink-2")}>
              {p === "attendance" ? `${t("hrreq.segAttendance")}${count(corrections.data?.items.length)}` : `${t("hrreq.segLeave")}${count(leave.data?.items.length)}`}
            </button>
          ))}
        </div>
      )}
      {shown === "attendance" ? <Corrections /> : <LeaveDecisions />}
    </>
  );
}

function LeaveDecisions() {
  const client = useQueryClient();
  const toast = useToast();
  const query = useHrLeave();
  const [rejecting, setRejecting] = useState<HrLeaveRequest | null>(null);
  const refresh = () => {
    void client.invalidateQueries({ queryKey: keys.hrLeave });
    void client.invalidateQueries({ queryKey: keys.board });
  };
  const approve = useMutation({
    mutationFn: (id: number) => api.decideLeave(id, "approve"),
    onSuccess: () => { toast(t("hrleave.approved")); refresh(); },
    onError: (e: unknown) => toast(e instanceof ApiError ? e.message : String(e), "error"),
  });
  if (query.isError) return <ErrorState onRetry={() => void query.refetch()} />;
  if (!query.data) return <SkeletonCards count={2} />;
  if (query.data.items.length === 0) return <EmptyState icon={<CircleCheck size={28} aria-hidden />} text={t("hrleave.empty")} />;
  return (
    <div className="flex flex-col gap-3">
      {query.data.items.map((r) => (
        <Card key={r.id} className="animate-item">
          <div className="flex items-start gap-2">
            <div className="min-w-0 flex-1">
              <p className="truncate text-[15px] font-bold">{r.employee}</p>
              <p className="truncate text-[12px] text-ink-2">{[r.job, r.office].filter(Boolean).join(" · ")}</p>
            </div>
            <LeavePill status={r.status} />
          </div>
          <p className="mt-2 flex items-center gap-2 text-[14px] font-semibold">
            <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ background: r.color || "var(--color-brand)" }} />
            {r.type}
          </p>
          <p className="mt-1 tabular-nums">{formatDate(r.from)}{r.to !== r.from && ` – ${formatDate(r.to)}`} · {t("leave.days", { n: r.days })}</p>
          {r.note && <p className="mt-1.5 text-[13px] text-ink-2">{r.note}</p>}
          <div className="mt-4 grid grid-cols-2 gap-2">
            <Button variant="secondary" disabled={approve.isPending} onClick={() => setRejecting(r)}>{t("hrreq.reject")}</Button>
            <Button pending={approve.isPending && approve.variables === r.id} onClick={() => approve.mutate(r.id)}>{t("hrreq.approve")}</Button>
          </div>
        </Card>
      ))}
      {rejecting && (
        <RejectSheet
          who={`${rejecting.employee} · ${formatDate(rejecting.from)} – ${formatDate(rejecting.to)}`}
          send={(note) => api.decideLeave(rejecting.id, "reject", note)}
          done={t("hrleave.rejected")}
          onDone={() => { setRejecting(null); refresh(); }}
          onClose={() => setRejecting(null)}
        />
      )}
    </div>
  );
}

function Corrections() {
  const client = useQueryClient();
  const toast = useToast();
  const query = useQuery({ queryKey: keys.hrCorrections, queryFn: () => api.hrCorrections("PENDING") });
  const [rejecting, setRejecting] = useState<Correction | null>(null);

  const refresh = () => {
    void client.invalidateQueries({ queryKey: keys.hrCorrections });
    void client.invalidateQueries({ queryKey: keys.board });
    void client.invalidateQueries({ queryKey: ["hrMonth"] });
  };
  const fail = (e: unknown) => toast(e instanceof ApiError ? e.message : String(e), "error");

  const approve = useMutation({
    mutationFn: (id: number) => api.approve(id),
    onSuccess: () => { toast(t("hrreq.approved")); refresh(); },
    onError: fail,
  });

  if (query.isError) return <ErrorState onRetry={() => void query.refetch()} />;
  if (!query.data) return <SkeletonCards count={2} />;
  if (query.data.items.length === 0) return <EmptyState icon={<CircleCheck size={28} aria-hidden />} text={t("hrreq.empty")} />;

  return (
    <div className="flex flex-col gap-3">
      {query.data.items.map((c) => (
        <Card key={c.id} className="animate-item">
          <div className="flex items-start gap-2">
            <div className="min-w-0 flex-1">
              <p className="truncate text-[15px] font-bold">{c.employee.name}</p>
              <p className="truncate text-[12px] text-ink-2">{c.employee.office}</p>
            </div>
            <span className="shrink-0 text-[15px] font-bold tabular-nums">{formatDate(c.date)}</span>
          </div>
          <p className="mt-2 text-[13px] font-semibold text-ink-2">{t(`corr.kind.${c.kind}`)} · {t("corr.asked", { times: askedTimes(c) })}</p>
          <p className="mt-1.5">{c.reason}</p>
          <div className="mt-4 grid grid-cols-2 gap-2">
            <Button variant="secondary" disabled={approve.isPending} onClick={() => setRejecting(c)}>{t("hrreq.reject")}</Button>
            <Button pending={approve.isPending && approve.variables === c.id} onClick={() => approve.mutate(c.id)}>{t("hrreq.approve")}</Button>
          </div>
        </Card>
      ))}
      {rejecting && (
        <RejectSheet
          who={`${rejecting.employee.name} · ${formatDate(rejecting.date)}`}
          send={(note) => api.reject(rejecting.id, note)}
          done={t("hrreq.rejected")}
          onDone={() => { setRejecting(null); refresh(); }}
          onClose={() => setRejecting(null)}
        />
      )}
    </div>
  );
}

function RejectSheet({ who, send, done, onDone, onClose }: { who: string; send: (note: string) => Promise<unknown>; done: string; onDone: () => void; onClose: () => void }) {
  const toast = useToast();
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | undefined>();
  const reject = useMutation({
    mutationFn: () => send(note.trim()),
    onSuccess: () => { toast(done); onDone(); },
    onError: (e: unknown) => setError(e instanceof ApiError ? e.message : String(e)),
  });
  return (
    <BottomSheet title={t("hrreq.rejectTitle")} onClose={onClose}>
      <div className="flex flex-col gap-4 pb-4">
        <p className="text-ink-2">{who}</p>
        <Field label={t("corr.reason")} required htmlFor="reject-note" error={error}>
          <TextArea id="reject-note" value={note} maxLength={300} placeholder={t("hrreq.rejectPh")} onChange={(e) => setNote(e.target.value)} className="min-h-[96px]" invalid={Boolean(error)} />
        </Field>
        <Button className="bg-danger text-white" pending={reject.isPending} onClick={() => (note.trim() ? reject.mutate() : setError(t("common.required")))}>{t("hrreq.reject")}</Button>
      </div>
    </BottomSheet>
  );
}
