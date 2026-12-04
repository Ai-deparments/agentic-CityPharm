// Frame 52, rebuilt without the overlap: info line under the heading, auto-generate interval (number + unit), security type, "QR-kod yaratish".
import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Info } from "lucide-react";
import { toast } from "sonner";
import { Button, Card, CardHeader, Field, Modal, Select } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { t as translate, tEnum, useT } from "@/i18n";
import { useAttendanceSettings, useGenerateQrCode, useUpdateSettings } from "../api/hooks";
import type { AttendanceSettings, QrCode, QrSecurity, QrUnit } from "../data/types";

const buildSchema = () =>
  z.object({
    qrEvery: z.string().min(1, translate("common.validation.required")),
    qrUnit: z.enum(["SECOND", "MINUTE", "HOUR"]),
    qrSecurity: z.enum(["PUBLIC_URL", "SIGNED_IN", "OFFICE_NETWORK"]),
  });
type FormValues = z.infer<ReturnType<typeof buildSchema>>;

const EVERY_OPTIONS = ["1", "5", "10", "15", "30", "60"].map((value) => ({ value, label: value }));
const QR_UNITS: QrUnit[] = ["SECOND", "MINUTE", "HOUR"];
const QR_SECURITIES: QrSecurity[] = ["PUBLIC_URL", "SIGNED_IN", "OFFICE_NETWORK"];

const toForm = (s: AttendanceSettings): FormValues => ({ qrEvery: String(s.qrEvery), qrUnit: s.qrUnit, qrSecurity: s.qrSecurity });

export function QrCodeSection() {
  const t = useT();
  const schema = useMemo(buildSchema, [t]);
  const unitOptions = useMemo(() => QR_UNITS.map((value) => ({ value, label: tEnum("attendance.qrUnit", value) })), [t]);
  const securityOptions = useMemo(() => QR_SECURITIES.map((value) => ({ value, label: tEnum("attendance.qrSecurity", value) })), [t]);
  const { data, isLoading } = useAttendanceSettings();
  const update = useUpdateSettings();
  const generate = useGenerateQrCode();
  const [qr, setQr] = useState<QrCode | null>(null);
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: data ? toForm(data) : undefined });

  useEffect(() => {
    if (data) reset(toForm(data));
  }, [data, reset]);

  const run = (values: FormValues) => {
    const patch = { qrEvery: Number(values.qrEvery), qrUnit: values.qrUnit, qrSecurity: values.qrSecurity };
    update.mutate(patch, {
      onSuccess: () =>
        generate.mutate(patch, {
          onSuccess: (code) => {
            setQr(code);
            toast.success(t("attendance.qr.generated"), { description: t("attendance.qr.generatedDescription", { every: patch.qrEvery, unit: tEnum("attendance.qrUnitLower", patch.qrUnit) }) });
          },
          onError: (error) => toast.error(t("attendance.qr.generateError"), { description: error.message }),
        }),
      onError: (error) => toast.error(t("attendance.qr.saveError"), { description: error.message }),
    });
  };

  const busy = update.isPending || generate.isPending;

  return (
    <Card padding="lg" className="flex flex-col gap-6">
      <CardHeader title={t("attendance.settings.section.qr")} />
      <p className="-mt-1 flex items-start gap-2 text-sm font-medium text-ink-2">
        <Info className="mt-0.5 size-4 shrink-0 text-icon" strokeWidth={1.5} aria-hidden />
        <span>
          {t("attendance.qr.info")}{" "}
          <button type="button" className="font-bold text-brand underline-offset-2 hover:underline" onClick={handleSubmit(run)} disabled={busy}>
            {t("attendance.qr.start")}
          </button>
        </span>
      </p>
      <form onSubmit={handleSubmit(run)} className="flex flex-col gap-8" aria-busy={isLoading}>
        <FormGrid>
          <Field label={t("attendance.qr.every")} required error={errors.qrEvery?.message ?? errors.qrUnit?.message}>
            <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,2.6fr)] gap-4">
              <Controller control={control} name="qrEvery" render={({ field }) => <Select aria-label={t("attendance.qr.interval")} options={EVERY_OPTIONS} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} disabled={isLoading} />} />
              <Controller control={control} name="qrUnit" render={({ field }) => <Select id="qr-unit" aria-label={t("attendance.qr.intervalUnit")} options={unitOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} disabled={isLoading} />} />
            </div>
          </Field>
          <Field label={t("attendance.qr.security")} required error={errors.qrSecurity?.message}>
            <Controller control={control} name="qrSecurity" render={({ field }) => <Select options={securityOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} disabled={isLoading} />} />
          </Field>
        </FormGrid>
        <div className="flex justify-end">
          <Button type="submit" loading={busy} disabled={isLoading}>
            {t("attendance.qr.generate")}
          </Button>
        </div>
      </form>
      <QrCodeModal qr={qr} onOpenChange={(open) => !open && setQr(null)} onRefresh={handleSubmit(run)} refreshing={busy} />
    </Card>
  );
}

/** Generated code preview with an expiry countdown (no reference frame — modest modal). */
function QrCodeModal({ qr, onOpenChange, onRefresh, refreshing }: { qr: QrCode | null; onOpenChange: (open: boolean) => void; onRefresh: () => void; refreshing: boolean }) {
  const t = useT();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!qr) return;
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, [qr]);
  const remaining = qr ? Math.max(0, Math.ceil((new Date(qr.expiresAt).getTime() - now) / 1000)) : 0;
  const cells = useMemo(() => (qr ? matrix(qr.token) : []), [qr]);

  return (
    <Modal
      open={qr !== null}
      onOpenChange={onOpenChange}
      size="sm"
      align="center"
      title={t("attendance.qr.modalTitle")}
      description={t("attendance.qr.modalDescription")}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            {t("common.action.done")}
          </Button>
          <Button onClick={onRefresh} loading={refreshing}>
            {t("attendance.qr.refresh")}
          </Button>
        </>
      }
    >
      <div className="mx-auto flex flex-col items-center gap-4">
        <svg viewBox="0 0 29 29" role="img" aria-label={t("attendance.qr.aria")} className="size-[220px] rounded-sm bg-white p-2 shadow-card">
          {cells.map(([x, y]) => (
            <rect key={`${x}-${y}`} x={x + 2} y={y + 2} width="1" height="1" className="fill-navy-900" />
          ))}
        </svg>
        <p className={remaining === 0 ? "text-sm font-semibold text-danger" : "text-sm font-medium text-ink-2"} aria-live="polite">
          {remaining === 0 ? t("attendance.qr.expired") : t("attendance.qr.expiresIn", { seconds: remaining })}
        </p>
        <p className="font-mono text-xs text-ink-3">{qr ? t("attendance.qr.token", { token: qr.token }) : null}</p>
      </div>
    </Modal>
  );
}

/** 25×25 QR-looking matrix derived from the token (finder squares + hashed modules). */
function matrix(token: string): [number, number][] {
  const size = 25;
  const cells: [number, number][] = [];
  const finder = (ox: number, oy: number) => {
    for (let y = 0; y < 7; y++)
      for (let x = 0; x < 7; x++) {
        const edge = x === 0 || y === 0 || x === 6 || y === 6;
        const core = x >= 2 && x <= 4 && y >= 2 && y <= 4;
        if (edge || core) cells.push([ox + x, oy + y]);
      }
  };
  finder(0, 0);
  finder(size - 7, 0);
  finder(0, size - 7);
  let h = 2166136261;
  for (const ch of token) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  const inFinder = (x: number, y: number) => (x < 8 && y < 8) || (x >= size - 8 && y < 8) || (x < 8 && y >= size - 8);
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++) {
      if (inFinder(x, y)) continue;
      h = Math.imul(h ^ (x * 31 + y * 17), 16777619) >>> 0;
      if ((h >>> 13) % 7 < 3) cells.push([x, y]);
    }
  return cells;
}
