// «Suhbatga taklif qilish / Пригласить на собеседование» from the candidate's card (2026-11-27): the branch, who
// meets them, the day and the time, a preview of what the candidate gets, then «Yuborish». The server sends it through
// the same function as the HR bot's buttons (recruitment/yollash/taklif.py send_now).
import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useLocaleStore, useT } from "@/i18n";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/misc";
import { inviteCard, inviteOptions, type InvitePart } from "../api/yollash-api";
import { yollashKeys } from "../api/yollash-hooks";
import { errorMessage } from "./yollash-ui";

// the server refuses in short English for its log; HR reads why in words (28.11)
const INVITE_ERRORS = {
  "the invitation is being sent now": "yollash.invite.err.sending",
  "this candidate is decided already": "yollash.invite.err.decided",
  "put the candidate on a vacancy first": "yollash.invite.err.noVacancy",
  "that branch has no point on the map": "yollash.invite.err.noPoint",
  "that person cannot meet the candidate here": "yollash.invite.err.host",
  "that time is not free or has passed": "yollash.invite.err.time",
} as const;

function inviteError(error: unknown, t: ReturnType<typeof useT>, fallback: string): string {
  const raw = errorMessage(error, "");
  if (raw in INVITE_ERRORS) return t(INVITE_ERRORS[raw as keyof typeof INVITE_ERRORS]);
  if (raw.startsWith("already invited")) return t("yollash.invite.err.already");
  return raw || fallback;
}

export function InviteDialog({ candidateId, open, onOpenChange }: { candidateId: number; open: boolean; onOpenChange: (open: boolean) => void }) {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const client = useQueryClient();
  const options = useQuery({ queryKey: ["recruitment", "yollash", "invite-options", candidateId], queryFn: () => inviteOptions(candidateId), enabled: open });
  const [officeId, setOfficeId] = useState("");
  const [hostId, setHostId] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  const [preview, setPreview] = useState<InvitePart[] | null>(null);
  // a refused preview (the time was taken, the invitation is being sent) was an endless skeleton (28.11): say why
  const [previewError, setPreviewError] = useState("");
  const [busy, setBusy] = useState(false);

  const data = options.data;
  const office = data?.offices.find((o) => String(o.id) === officeId);
  const day = data?.days.find((d) => d.date === date);
  const reschedule = Boolean(data?.sent);

  useEffect(() => {
    if (!open || !data) return;
    // the vacancy's own interviewer first (its hiring team's first person), at the first branch that lists them
    const preferred = data.defaultHostId ?? null;
    const withPreferred = preferred === null ? undefined : data.offices.find((o) => o.hosts.some((h) => h.id === preferred));
    const first = withPreferred ?? data.offices[0];
    setOfficeId(first ? String(first.id) : "");
    const host = (withPreferred && first?.hosts.find((h) => h.id === preferred)) || first?.hosts[0];
    setHostId(host ? String(host.id) : "");
    const firstDay = data.days.find((d) => d.slots.length);
    setDate(firstDay?.date ?? "");
    setTime(firstDay?.slots[0] ?? "");
    setPreview(null);
  }, [open, data]);

  const body = useMemo(
    () => (office && hostId && date && time ? { officeId: office.id, hostId: Number(hostId), date, time, reschedule } : null),
    [office, hostId, date, time, reschedule],
  );

  useEffect(() => {
    setPreview(null);
    setPreviewError("");
    if (!open || !body) return;
    let live = true;
    inviteCard(candidateId, { ...body, preview: true })
      .then((answer) => live && setPreview(answer.preview))
      .catch((error) => live && setPreviewError(inviteError(error, t, t("yollash.invite.previewFailed"))));
    return () => {
      live = false;
    };
  }, [open, body, candidateId, t]);

  const send = async () => {
    if (!body) return;
    setBusy(true);
    try {
      await inviteCard(candidateId, body);
      toast.success(t("yollash.invite.sent"));
      await client.invalidateQueries({ queryKey: yollashKeys.card(candidateId) });
      // the next open shows «already invited» and offers a new time, not the old form refused by the server
      await client.invalidateQueries({ queryKey: ["recruitment", "yollash", "invite-options", candidateId] });
      onOpenChange(false);
    } catch (error) {
      toast.error(inviteError(error, t, t("yollash.invite.failed")));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onOpenChange={(next) => !busy && onOpenChange(next)}
      size="lg"
      title={reschedule ? t("yollash.invite.moveTitle") : t("yollash.invite.title")}
      description={t("yollash.invite.description")}
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={busy}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={busy} disabled={!body || Boolean(previewError)}>
            {t("yollash.invite.send")}
          </Button>
        </>
      }
    >
      {options.isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : !data || data.offices.length === 0 ? (
        <Alert tone="warn" title={t("yollash.invite.noOffices")} />
      ) : (
        <div className="flex flex-col gap-4">
          {data.sent ? (
            <Alert tone="info" title={t("yollash.invite.already", { office: data.sent.office, date: data.sent.date ?? "", time: data.sent.time ?? "" })} />
          ) : null}
          {data.open && data.open.status === "PICKING" ? (
            <Alert tone="info" title={t("yollash.invite.picking", { name: data.open.by || "HR" })} />
          ) : null}
          <Field label={t("yollash.invite.office")}>
            <Select
              options={data.offices.map((o) => ({ value: String(o.id), label: o.name }))}
              value={officeId}
              onValueChange={(value) => {
                setOfficeId(value);
                const next = data.offices.find((o) => String(o.id) === value);
                const host = next?.hosts.find((h) => h.id === data.defaultHostId) ?? next?.hosts[0];
                setHostId(host ? String(host.id) : "");
              }}
            />
          </Field>
          <Field label={t("yollash.invite.host")} hint={office?.hostsAreFallback ? t("yollash.invite.hostsFallback") : undefined}>
            <Select options={(office?.hosts ?? []).map((h) => ({ value: String(h.id), label: h.name }))} value={hostId} onValueChange={setHostId}
              placeholder={t("yollash.invite.noHosts")} />
          </Field>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label={t("yollash.invite.day")}>
              <Select
                options={data.days.filter((d) => d.slots.length).map((d) => ({ value: d.date, label: `${locale === "ru" ? d.ru : d.uz} · ${d.date.slice(8, 10)}.${d.date.slice(5, 7)}` }))}
                value={date}
                onValueChange={(value) => {
                  setDate(value);
                  setTime(data.days.find((d) => d.date === value)?.slots[0] ?? "");
                }}
              />
            </Field>
            <Field label={t("yollash.invite.time")}>
              <Select options={(day?.slots ?? []).map((s) => ({ value: s, label: s }))} value={time} onValueChange={setTime} />
            </Field>
          </div>
          <div className="flex flex-col gap-2 rounded-md border border-line p-4">
            <span className="text-sm font-semibold text-ink">{t("yollash.invite.preview")}</span>
            {previewError ? (
              <p className="text-sm text-danger">{previewError}</p>
            ) : preview === null ? (
              <Skeleton className="h-16 w-full" />
            ) : (
              <ol className="flex flex-col gap-2">
                {preview.map((part, index) => (
                  <li key={`${part.kind}-${index}`} className="text-sm text-ink-2">
                    <span className="font-semibold text-ink">{t(`yollash.invite.part.${part.kind}` as Parameters<typeof t>[0])}</span>
                    {part.text ? <p className="mt-0.5 whitespace-pre-wrap">{part.text}</p> : null}
                    {part.caption ? <p className="mt-0.5">{part.caption}</p> : null}
                    {part.latitude !== undefined ? <p className="mt-0.5">{part.latitude.toFixed(5)}, {part.longitude?.toFixed(5)}</p> : null}
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
}
