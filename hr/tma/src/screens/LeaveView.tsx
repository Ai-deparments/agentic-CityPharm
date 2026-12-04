// «Taʼtil» (03.12): one's balances this year, a big «Taʼtil soʻrash», and one's requests with HR's answer. The request
// goes to the server as one's OWN (time_off/tma.py never takes an employee id from here); HR decides it in the HR bot
// or the cabinet, and the answer comes to this bot.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarPlus, TreePalm } from "lucide-react";
import { api, ApiError, keys } from "@/api/client";
import type { LeaveBalance, LeaveData, LeaveRequest, LeaveStatus } from "@/api/types";
import { BottomSheet } from "@/components/BottomSheet";
import { Chip, SectionTitle } from "@/components/bits";
import { useToast } from "@/components/toast";
import { Button, Card, EmptyState, ErrorState, Field, Pill, SkeletonCards, TextArea, TextInput, type Tone } from "@/components/ui";
import { t, tEnum } from "@/i18n";
import { formatDate } from "@/lib/format";

const statusTone: Record<LeaveStatus, Tone> = { PENDING: "info", APPROVED: "success", REJECTED: "danger", CANCELLED: "neutral" };
export const LeavePill = ({ status }: { status: LeaveStatus }) => <Pill tone={statusTone[status]}>{tEnum("leave", status)}</Pill>;

const num = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1).replace(".", ","));

export function LeaveView() {
  const query = useQuery({ queryKey: keys.leave, queryFn: api.leave });
  const [asking, setAsking] = useState(false);
  const [cancelling, setCancelling] = useState<LeaveRequest | null>(null);

  if (query.isError) return <ErrorState onRetry={() => void query.refetch()} />;
  if (!query.data) return <SkeletonCards count={3} />;
  const data = query.data;

  return (
    <>
      <Balances balances={data.balances} />
      <Button className="mt-4 h-14 text-[16px]" disabled={data.types.length === 0} onClick={() => setAsking(true)}>
        <CalendarPlus size={20} aria-hidden />
        {t("leave.ask")}
      </Button>
      {data.types.length === 0 && <p className="mt-2 px-1 text-[13px] text-ink-2">{t("leave.noTypes")}</p>}

      <SectionTitle>{t("leave.mine")}</SectionTitle>
      {data.requests.length === 0 ? (
        <EmptyState icon={<TreePalm size={28} aria-hidden />} text={t("leave.none")} />
      ) : (
        <div className="flex flex-col gap-2.5">
          {data.requests.map((r) => (
            <RequestCard key={r.id} request={r} onCancel={() => setCancelling(r)} />
          ))}
        </div>
      )}
      {asking && <AskSheet data={data} onClose={() => setAsking(false)} />}
      {cancelling && <CancelSheet request={cancelling} onClose={() => setCancelling(null)} />}
    </>
  );
}

function Balances({ balances }: { balances: LeaveBalance[] }) {
  if (balances.length === 0) return <Card><p className="text-ink-2">{t("leave.noBalances")}</p></Card>;
  return (
    <>
      <SectionTitle>{t("leave.balances")}</SectionTitle>
      <div className="-mx-4 flex snap-x gap-2.5 overflow-x-auto px-4 pb-1">
        {balances.map((b) => (
          <Card key={b.typeId} className="min-w-[150px] flex-1 snap-start">
            <p className="flex items-center gap-2 truncate text-[13px] font-semibold text-ink-2">
              <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ background: b.color || "var(--color-brand)" }} />
              <span className="truncate">{b.type}</span>
            </p>
            <p className="mt-2 flex items-baseline gap-1.5">
              <span className="text-[30px] font-bold leading-8 tabular-nums">{num(b.days)}</span>
              <span className="text-[13px] font-semibold text-ink-2">{t("leave.daysLeft")}</span>
            </p>
            {b.entitled > 0 && <p className="mt-1 text-[12px] text-ink-3">{t("leave.of", { n: num(b.entitled) })}</p>}
            {b.pending > 0 && <p className="mt-0.5 text-[12px] font-semibold text-violet">{t("leave.pendingDays", { n: num(b.pending) })}</p>}
          </Card>
        ))}
      </div>
    </>
  );
}

function RequestCard({ request: r, onCancel }: { request: LeaveRequest; onCancel: () => void }) {
  return (
    <Card className="animate-item">
      <div className="flex items-center gap-2">
        <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ background: r.color || "var(--color-brand)" }} />
        <p className="min-w-0 flex-1 truncate text-[15px] font-bold">{r.type}</p>
        <LeavePill status={r.status} />
      </div>
      <p className="mt-1.5 text-[14px] font-semibold tabular-nums">
        {formatDate(r.from)}{r.to !== r.from && ` – ${formatDate(r.to)}`}
        <span className="font-medium text-ink-2"> · {t("leave.days", { n: num(r.days) })}</span>
      </p>
      {r.note && <p className="mt-1.5 text-[13px] text-ink-2">{t("leave.yourNote", { note: r.note })}</p>}
      {r.decisionComment && <p className="mt-2 rounded-control bg-subtle px-3 py-2 text-[13px] text-ink-2">{t("leave.hrNote", { note: r.decisionComment })}</p>}
      {r.canCancel && (
        <Button variant="danger-ghost" className="mt-2 h-11" onClick={onCancel}>{t("leave.cancel")}</Button>
      )}
    </Card>
  );
}

/** Calendar days from..to inclusive — the server counts a request the same way (services.inclusive_days). */
function span(from: string, to: string): number {
  const a = Date.parse(`${from}T00:00:00Z`);
  const b = Date.parse(`${to}T00:00:00Z`);
  return Number.isNaN(a) || Number.isNaN(b) || b < a ? 0 : Math.round((b - a) / 86_400_000) + 1;
}

function AskSheet({ data, onClose }: { data: LeaveData; onClose: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const [typeId, setTypeId] = useState<number>(data.types[0]?.id ?? 0);
  const [from, setFrom] = useState(data.today);
  const [to, setTo] = useState(data.today);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | undefined>();
  const days = span(from, to);
  const balance = data.balances.find((b) => b.typeId === typeId);

  const send = useMutation({
    mutationFn: () => api.askLeave({ typeId, from, to, note: note.trim() }),
    onSuccess: () => {
      toast(t("leave.sent"));
      void client.invalidateQueries({ queryKey: keys.leave });
      void client.invalidateQueries({ queryKey: keys.requests });
      onClose();
    },
    onError: (e: unknown) => setError(e instanceof ApiError ? e.message : String(e)),
  });
  const submit = () => {
    if (!from || !to || days === 0) return setError(t("leave.form.badRange"));
    setError(undefined);
    send.mutate();
  };

  return (
    <BottomSheet title={t("leave.form.title")} onClose={onClose}>
      <div className="flex flex-col gap-4 pb-4">
        <Field label={t("leave.form.type")} required>
          <div className="flex flex-wrap gap-2">
            {data.types.map((type) => (
              <Chip key={type.id} active={type.id === typeId} onClick={() => setTypeId(type.id)}>{type.name}</Chip>
            ))}
          </div>
          {balance && <p className="text-[13px] text-ink-2">{t("leave.form.left", { n: num(balance.days) })}</p>}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t("leave.form.from")} required htmlFor="leave-from">
            <TextInput id="leave-from" type="date" value={from} min={data.today} onChange={(e) => { setFrom(e.target.value); if (to < e.target.value) setTo(e.target.value); }} />
          </Field>
          <Field label={t("leave.form.to")} required htmlFor="leave-to">
            <TextInput id="leave-to" type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} invalid={days === 0} />
          </Field>
        </div>
        {days > 0 && <p className="-mt-2 text-[13px] text-ink-2">{t("leave.form.span", { n: days })}</p>}
        <Field label={t("leave.form.note")} optional htmlFor="leave-note" error={error}>
          <TextArea id="leave-note" value={note} maxLength={300} placeholder={t("leave.form.notePh")} onChange={(e) => setNote(e.target.value)} className="min-h-[88px]" />
        </Field>
        <Button className="h-14 text-[16px]" pending={send.isPending} disabled={!typeId} onClick={submit}>{t("leave.form.send")}</Button>
      </div>
    </BottomSheet>
  );
}

function CancelSheet({ request, onClose }: { request: LeaveRequest; onClose: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const cancel = useMutation({
    mutationFn: () => api.cancelLeave(request.id),
    onSuccess: () => {
      toast(t("leave.cancelled"));
      void client.invalidateQueries({ queryKey: keys.leave });
      onClose();
    },
    onError: (e: unknown) => toast(e instanceof ApiError ? e.message : String(e), "error"),
  });
  return (
    <BottomSheet title={t("leave.cancelAsk")} onClose={onClose}>
      <div className="flex flex-col gap-3 pb-4">
        <p className="text-ink-2">{request.type} · {formatDate(request.from)} – {formatDate(request.to)}</p>
        <Button className="bg-danger text-white" pending={cancel.isPending} onClick={() => cancel.mutate()}>{t("leave.cancelYes")}</Button>
        <Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button>
      </div>
    </BottomSheet>
  );
}
