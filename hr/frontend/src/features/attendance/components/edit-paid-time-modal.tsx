// Frame 47: "To'langan vaqtni tahrirlash" — read-only date, paid time "00:00" with clock icon, note, Bekor qilish / Saqlash.
import { useEffect, useMemo } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Clock } from "lucide-react";
import { Button, DatePicker, Field, Input, Modal } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { t as translate, useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import { TODAY_ISO } from "../data/dates";
import { formatDuration, parseHHmm } from "../data/time";
import type { AttendanceRecord } from "../data/types";

const buildSchema = () =>
  z.object({
    paidTime: z
      .string()
      .min(1, translate("attendance.editPaid.required"))
      .refine((value) => parseHHmm(value) !== null, translate("attendance.editPaid.format")),
    note: z.string().max(200, translate("common.validation.maxLength", { max: 200 })),
  });
type FormValues = z.infer<ReturnType<typeof buildSchema>>;

export interface EditPaidTimeModalProps {
  record: AttendanceRecord | null;
  onOpenChange: (open: boolean) => void;
  loading?: boolean;
  onSave: (record: AttendanceRecord, input: { paidMin: number; note: string }) => void;
}

export function EditPaidTimeModal({ record, onOpenChange, loading = false, onSave }: EditPaidTimeModalProps) {
  const t = useT();
  const schema = useMemo(buildSchema, [t]);
  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { paidTime: "", note: "" } });

  useEffect(() => {
    if (record) reset({ paidTime: "", note: record.note ?? "" });
  }, [record, reset]);

  const open = record !== null;
  const totalLabel = !record || record.date === TODAY_ISO ? t("attendance.clockOut.totalToday") : t("attendance.clockOut.totalOn", { date: formatDate(record.date) });

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      size="md"
      title={t("attendance.editPaid.title")}
      onSubmit={handleSubmit((values) => {
        if (!record) return;
        onSave(record, { paidMin: parseHHmm(values.paidTime) ?? 0, note: values.note });
      })}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={loading}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={loading}>
            {t("common.action.save")}
          </Button>
        </>
      }
    >
      {record ? (
        <>
          <p className="-mt-1 flex items-center gap-2 text-sm font-medium text-ink-2">
            <InfoGlyph />
            <span>
              {totalLabel} <span className="font-bold text-ink">{formatDuration(record.loggedMin)}</span>
            </span>
          </p>
          <FormGrid columns={2} className="mt-7">
            <Field label={<span className="sr-only">{t("attendance.editPaid.date")}</span>}>
              <Controller control={control} name="paidTime" render={() => <DatePicker value={record.date} variant="filled" disabled aria-label={t("attendance.editPaid.attendanceDate")} />} />
            </Field>
            <Field label={<span className="sr-only">{t("attendance.editPaid.paidTime")}</span>} error={errors.paidTime?.message}>
              <Input placeholder="00:00" inputMode="numeric" autoComplete="off" trailing={<Clock strokeWidth={1.5} />} {...register("paidTime")} />
            </Field>
            <Field label={t("common.label.note")} className="col-span-full" error={errors.note?.message}>
              <Input placeholder={t("attendance.clockOut.notePlaceholder")} {...register("note")} />
            </Field>
          </FormGrid>
        </>
      ) : null}
    </Modal>
  );
}

function InfoGlyph() {
  return (
    <svg viewBox="0 0 16 16" className="size-4 shrink-0 text-icon" fill="none" stroke="currentColor" strokeWidth="1.3" aria-hidden>
      <circle cx="8" cy="8" r="6.6" />
      <path d="M8 7.2v4M8 5h.01" strokeLinecap="round" />
    </svg>
  );
}
