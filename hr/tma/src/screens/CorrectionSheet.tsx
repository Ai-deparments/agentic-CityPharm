// "Tuzatish soʻrovi": the person forgot to mark (or the mark is wrong) — they say when and why; HR decides, and only
// an approved request changes the day (on the server, in the journal).
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, keys } from "@/api/client";
import type { Correction } from "@/api/types";
import { BottomSheet } from "@/components/BottomSheet";
import { useToast } from "@/components/toast";
import { Button, Field, TextArea, TextInput } from "@/components/ui";
import { Chip } from "@/components/bits";
import { t } from "@/i18n";

type Kind = Correction["kind"];
const KINDS: Kind[] = ["FORGOT_IN", "FORGOT_OUT", "OTHER"];
const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;

export function CorrectionSheet({ date, maxDate, kind: initialKind, onClose }: { date: string; maxDate: string; kind?: Kind; onClose: () => void }) {
  const client = useQueryClient();
  const toast = useToast();
  const [day, setDay] = useState(date);
  const [kind, setKind] = useState<Kind>(initialKind ?? "FORGOT_OUT");
  const [clockIn, setClockIn] = useState("");
  const [clockOut, setClockOut] = useState("");
  const [reason, setReason] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);

  const needIn = kind === "FORGOT_IN";
  const needOut = kind === "FORGOT_OUT";

  const send = useMutation({
    mutationFn: () => api.createCorrection({
      date: day,
      clockIn: clockIn || undefined,
      clockOut: clockOut || undefined,
      reason: reason.trim(),
    }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.requests });
      void client.invalidateQueries({ queryKey: ["month"] });
      toast(t("corr.sent"));
      onClose();
    },
    onError: (e: unknown) => setServerError(e instanceof ApiError ? e.message : String(e)),
  });

  const submit = () => {
    const next: Record<string, string> = {};
    if (!day) next.date = t("common.required");
    if (needIn && !HHMM.test(clockIn)) next.clockIn = t("corr.timeNeeded");
    if (needOut && !HHMM.test(clockOut)) next.clockOut = t("corr.timeNeeded");
    if (clockIn && !HHMM.test(clockIn)) next.clockIn = t("corr.timeNeeded");
    if (clockOut && !HHMM.test(clockOut)) next.clockOut = t("corr.timeNeeded");
    if (!reason.trim()) next.reason = t("common.required");
    else if (reason.trim().length > 300) next.reason = t("corr.reasonLong");
    setErrors(next);
    setServerError(null);
    if (Object.keys(next).length === 0) send.mutate();
  };

  return (
    <BottomSheet title={t("corr.title")} onClose={onClose}>
      <div className="flex flex-col gap-4 pb-4">
        <Field label={t("corr.date")} required htmlFor="corr-date" error={errors.date}>
          <TextInput id="corr-date" type="date" value={day} max={maxDate} onChange={(e) => setDay(e.target.value)} invalid={Boolean(errors.date)} />
        </Field>
        <div className="flex flex-col gap-1.5">
          <span className="text-[13px] font-semibold">{t("corr.kind")}</span>
          <div className="flex flex-wrap gap-2">
            {KINDS.map((k) => <Chip key={k} active={kind === k} onClick={() => setKind(k)}>{t(`corr.kind.${k}`)}</Chip>)}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t("corr.clockIn")} required={needIn} optional={!needIn} htmlFor="corr-in" error={errors.clockIn}>
            <TextInput id="corr-in" type="time" value={clockIn} onChange={(e) => setClockIn(e.target.value)} invalid={Boolean(errors.clockIn)} />
          </Field>
          <Field label={t("corr.clockOut")} required={needOut} optional={!needOut} htmlFor="corr-out" error={errors.clockOut}>
            <TextInput id="corr-out" type="time" value={clockOut} onChange={(e) => setClockOut(e.target.value)} invalid={Boolean(errors.clockOut)} />
          </Field>
        </div>
        <Field label={t("corr.reason")} required htmlFor="corr-reason" error={errors.reason}>
          <TextArea id="corr-reason" value={reason} maxLength={300} placeholder={t("corr.reasonPh")} onChange={(e) => setReason(e.target.value)} invalid={Boolean(errors.reason)} className="min-h-[96px]" />
        </Field>
        {serverError && <p role="alert" className="rounded-control bg-danger-soft px-3 py-2.5 text-[14px] text-danger">{serverError}</p>}
        <Button onClick={submit} pending={send.isPending}>{t("common.save")}</Button>
      </div>
    </BottomSheet>
  );
}
