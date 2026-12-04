// "Bugun": where the person stands today and the one big action, Keldim or Ketdim. The time is the server's: the phone
// only sends where it is (for the branch radius) and, while the settings ask for it, a selfie taken now (SelfieSheet);
// the server decides, records and may refuse with its own words.
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, Clock, MapPin } from "lucide-react";
import { api, ApiError, keys } from "@/api/client";
import type { CheckBody, SessionPart, Today } from "@/api/types";
import { MainAction } from "@/components/MainAction";
import { useFooterSlot } from "@/components/Screen";
import { useToast } from "@/components/toast";
import { Button, Card, ErrorState, Pill, Skeleton } from "@/components/ui";
import { SectionTitle } from "@/components/bits";
import { t } from "@/i18n";
import { formatDuration } from "@/lib/format";
import { tg } from "@/lib/telegram";
import { SelfieSheet } from "./SelfieSheet";

/** A mark's selfie, small, beside its time (own marks only: the server answers 404 for anything else). */
function SessionThumb({ session, side }: { session: SessionPart; side: "in" | "out" }) {
  const has = side === "in" ? session.photoIn : session.photoOut;
  const photo = useQuery({ queryKey: keys.photo(session.id, side), queryFn: () => api.photo(session.id, side), enabled: has, staleTime: Infinity });
  if (!has || !photo.data) return null;
  return <img src={photo.data} alt={t(side === "in" ? "photo.thumbIn" : "photo.thumbOut")} className="size-9 shrink-0 rounded-full bg-neutral-soft object-cover" />;
}

/** Worked minutes now: the server's count when it answered, plus the time since while a session is open. */
function useWorked(today: Today | undefined, fetchedAt: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (today?.state !== "in") return;
    const id = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(id);
  }, [today?.state]);
  if (!today) return 0;
  return today.workedMin + (today.state === "in" ? Math.max(0, (now - fetchedAt) / 60_000) : 0);
}

export function TodayView({ showAction = true }: { showAction?: boolean }) {
  const slot = useFooterSlot();
  const client = useQueryClient();
  const toast = useToast();
  const query = useQuery({ queryKey: keys.today, queryFn: api.today, refetchInterval: 60_000 });
  const today = query.data;
  const worked = useWorked(today, query.dataUpdatedAt);
  const [refusal, setRefusal] = useState<{ text: string; settings?: boolean } | null>(null);
  const [locating, setLocating] = useState(false);
  const [selfie, setSelfie] = useState<"in" | "out" | null>(null);

  const mark = useMutation({
    mutationFn: async ({ kind, photo }: { kind: "in" | "out"; photo?: string }) => {
      setRefusal(null);
      setLocating(true);
      let body: CheckBody = photo ? { photo } : {};
      try {
        const where = await tg.location();
        if (where) body = { ...body, lat: where.lat, lon: where.lon, accuracy: where.accuracy };
        else if (today?.geofence.required) throw new ApiError(0, "location_failed", t("today.locationFailed"));
      } finally {
        setLocating(false);
      }
      return kind === "in" ? api.checkin(body) : api.checkout(body);
    },
    onSuccess: (next, { kind }) => {
      setSelfie(null);
      client.setQueryData(keys.today, next);
      void client.invalidateQueries({ queryKey: ["month"] });
      const part = kind === "in" ? next.sessions[next.sessions.length - 1]?.in : next.sessions[next.sessions.length - 1]?.out;
      toast(t(kind === "in" ? "today.doneIn" : "today.doneOut", { time: part ?? "" }), "success");
    },
    onError: (error: unknown) => {
      setSelfie(null);                             // the refusal shows under the card; a new tap takes a new selfie
      const e = error instanceof ApiError ? error : new ApiError(0, "unknown", String(error));
      setRefusal({ text: e.message, settings: e.code === "location_failed" && tg.canOpenLocationSettings() });
      tg.haptic("error");
      void client.invalidateQueries({ queryKey: keys.today });
    },
  });

  if (query.isError) return <ErrorState onRetry={() => void query.refetch()} />;
  if (!today) {
    return (
      <div role="status" aria-label="Yuklanmoqda" className="flex flex-col gap-3">
        <Card><Skeleton className="h-6 w-3/5" /><Skeleton className="mt-3 h-10 w-2/5" /><Skeleton className="mt-4 h-4 w-4/5" /></Card>
        <Card><Skeleton className="h-4 w-1/2" /></Card>
      </div>
    );
  }

  const first = today.sessions[0];
  const last = today.sessions[today.sessions.length - 1];
  const action = today.state === "in" ? "out" : "in";
  const pending = mark.isPending || locating;

  return (
    <>
      <Card className="p-5">
        <p className="text-[13px] font-semibold text-ink-2">{today.workday ? t("today.schedule", { start: today.schedule.start, end: today.schedule.end }) : t("today.dayOff")}</p>
        {today.state === "not_in" && (
          <>
            <h2 className="mt-2 text-[22px] font-bold leading-7">{t("today.notIn")}</h2>
            <p className="mt-1 text-ink-2">{t("today.notInHint")}</p>
          </>
        )}
        {today.state === "in" && first && (
          <>
            <h2 className="mt-2 text-[22px] font-bold leading-7">{t("today.in", { time: first.in })}</h2>
            <p className="mt-1 text-[32px] font-bold leading-10 tabular-nums text-brand">{formatDuration(worked)}</p>
          </>
        )}
        {today.state === "out" && first && last && (
          <>
            <h2 className="mt-2 text-[22px] font-bold leading-7">{t("today.out", { from: first.in, to: last.out ?? "—" })}</h2>
            <p className="mt-1 text-[32px] font-bold leading-10 tabular-nums">{formatDuration(worked)}</p>
          </>
        )}
        <div className="mt-3 flex flex-wrap gap-2">
          {today.lateMin !== null && today.lateMin > 0 && <Pill tone="info">{t("today.late", { n: today.lateMin })}</Pill>}
          {today.lateMin === 0 && <Pill tone="success">{t("today.onTime")}</Pill>}
          {today.sessions.some((s) => s.autoClosed) && <Pill tone="danger">{t("today.autoClosed")}</Pill>}
        </div>
        <p className="mt-4 flex items-center gap-1.5 border-t border-line pt-3 text-[13px] text-ink-2">
          <MapPin size={16} aria-hidden className="shrink-0" />
          {today.geofence.branch
            ? today.geofence.required && today.geofence.radiusM
              ? t("today.branch", { name: today.geofence.branch, radius: today.geofence.radiusM })
              : t("today.branchFree", { name: today.geofence.branch })
            : t("today.noBranch")}
        </p>
      </Card>

      {refusal && (
        <div role="alert" className="animate-item mt-3 flex gap-3 rounded-card bg-danger-soft p-4 text-danger">
          <CircleAlert size={20} aria-hidden className="mt-0.5 shrink-0" />
          <div className="min-w-0 flex-1">
            <p className="font-bold">{t("today.refused")}</p>
            <p className="mt-0.5 text-[14px] text-ink">{refusal.text}</p>
            {refusal.settings && <Button variant="secondary" className="mt-3 h-11" onClick={() => tg.openLocationSettings()}>{t("today.openSettings")}</Button>}
          </div>
        </div>
      )}

      {today.sessions.length > 0 && (
        <>
          <SectionTitle>{t("today.sessions")}</SectionTitle>
          <Card className="py-1">
            {today.sessions.map((s, i) => (
              <div key={i} className="flex min-h-12 items-center gap-3 border-b border-line py-2 last:border-b-0">
                <Clock size={18} aria-hidden className="shrink-0 text-ink-3" />
                <SessionThumb session={s} side="in" />
                <span className="flex-1 font-semibold tabular-nums">{s.in} – {s.out ?? "…"}</span>
                {s.autoClosed && <Pill tone="danger">{t("today.autoClosed")}</Pill>}
                {s.place && <span className="max-w-[40%] truncate text-[13px] text-ink-2">{s.place}</span>}
              </div>
            ))}
          </Card>
        </>
      )}

      {showAction && !selfie && slot && createPortal(
        <MainAction
          label={locating ? t("today.locating") : t(action === "in" ? "today.keldim" : "today.ketdim")}
          onPress={() => (today.photoRequired ? setSelfie(action) : mark.mutate({ kind: action }))}
          pending={pending}
        />,
        slot,
      )}
      {selfie && (
        <SelfieSheet
          kind={selfie}
          sending={pending}
          onSend={(photo) => mark.mutate({ kind: selfie, photo })}
          onClose={() => !pending && setSelfie(null)}
        />
      )}
    </>
  );
}
