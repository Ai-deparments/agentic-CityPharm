// "Add New Time Off" drawer (frames 34, 35) — also used for editing an existing request. With `forEmployee` it is HR's
// «Taʼtil qoʻshish» (03.12): the employee is chosen first and the leave is saved already approved (approveNow).
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Button, DatePicker, Drawer, Field, Input, RadioCard, RadioCardGroup, Select } from "@/components/ui";
import { FileField, FormGrid } from "@/components/shared";
import { t, tEnum, useT } from "@/i18n";
import { HttpError } from "@/lib/http";
import { useCreateRequest, useUpdateRequest } from "../api/queries";
import type { DurationMode, LeaveType, TimeOffRequest } from "../data/types";
import { MemberSearch } from "./member-search";

const DURATION_MODES: readonly DurationMode[] = ["single", "multiple"];

const schema = z
  .object({
    typeId: z.string().min(1, t("time-off.form.typeRequired")),
    mode: z.enum(["single", "multiple"]),
    from: z.string().min(1, t("time-off.form.fromRequired")),
    to: z.string(),
    note: z.string().max(500, t("common.validation.maxLength", { max: 500 })),
    attachment: z.instanceof(File).nullable(),
    assigneeId: z.string().nullable(),
    employeeId: z.string().nullable(),
  })
  .superRefine((value, ctx) => {
    if (value.mode !== "multiple") return;
    if (!value.to) ctx.addIssue({ code: "custom", path: ["to"], message: t("time-off.form.toRequired") });
    else if (value.to < value.from) ctx.addIssue({ code: "custom", path: ["to"], message: t("common.validation.endBeforeStart") });
  });

type FormValues = z.infer<typeof schema>;

const EMPTY: FormValues = { typeId: "", mode: "multiple", from: "", to: "", note: "", attachment: null, assigneeId: null, employeeId: null };

const fromRequest = (request: TimeOffRequest): FormValues => ({
  typeId: request.typeId,
  mode: request.from === request.to ? "single" : "multiple",
  from: request.from,
  to: request.to,
  note: request.note,
  attachment: null,
  assigneeId: request.assigneeId,
  employeeId: null,
});

interface RequestFormDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** When set the drawer edits this request instead of creating a new one. */
  request?: TimeOffRequest | null;
  types: readonly LeaveType[] | undefined;
  /** HR's «Taʼtil qoʻshish»: pick the employee; saved already approved. */
  forEmployee?: boolean;
}

export function RequestFormDrawer({ open, onOpenChange, request, types, forEmployee = false }: RequestFormDrawerProps) {
  const t = useT();
  const create = useCreateRequest();
  const update = useUpdateRequest();
  const editing = Boolean(request);

  const {
    control,
    register,
    handleSubmit,
    reset,
    watch,
    clearErrors,
    setError,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });

  useEffect(() => {
    if (open) reset(request ? fromRequest(request) : EMPTY);
  }, [open, request, reset]);

  const mode = watch("mode");
  const pending = create.isPending || update.isPending;

  // The resolver only re-validates the field that changed, so a stale "End date" error would survive a switch to Single Day.
  useEffect(() => {
    if (mode === "single") clearErrors("to");
  }, [mode, clearErrors]);

  const submit = handleSubmit((values) => {
    if (forEmployee && !editing && !values.employeeId) {
      setError("employeeId", { message: t("time-off.form.employeeRequired") });
      return;
    }
    const to = values.mode === "single" ? values.from : values.to;
    const input = {
      typeId: values.typeId,
      from: values.from,
      to,
      note: values.note.trim(),
      attachmentName: values.attachment?.name ?? request?.attachmentName ?? null,
      assigneeId: values.assigneeId,
      ...(forEmployee && !editing && values.employeeId ? { employeeId: values.employeeId, approveNow: true } : {}),
    };
    const done = (message: string) => {
      toast.success(message);
      onOpenChange(false);
    };
    const fail = () => toast.error(t("time-off.toast.requestSaveFailed"));
    if (request) update.mutate({ id: request.id, input }, { onSuccess: () => done(t("time-off.toast.requestUpdated")), onError: fail });
    else
      create.mutate(input, {
        onSuccess: () => done(forEmployee ? t("time-off.toast.leaveAdded") : t("time-off.toast.requestCreated")),
        onError: (error) => (error instanceof HttpError && error.message && forEmployee ? toast.error(error.message) : fail()),
      });
  });

  const activeTypes = (types ?? []).filter((type) => type.enabled || type.id === request?.typeId);

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? t("time-off.form.titleEdit") : forEmployee ? t("time-off.form.titleAdd") : t("time-off.form.titleNew")}
      onSubmit={submit}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={pending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={pending}>
            {editing ? t("common.action.save") : t("common.action.create")}
          </Button>
        </>
      }
    >
      <FormGrid>
        {forEmployee && !editing ? (
          <Field label={t("common.label.employee")} required hint={t("time-off.form.employeeHint")} error={errors.employeeId?.message}>
            <Controller
              control={control}
              name="employeeId"
              render={({ field }) => (
                <MemberSearch value={field.value} onChange={(v) => { field.onChange(v); clearErrors("employeeId"); }} onBlur={field.onBlur} placeholder={t("time-off.form.searchEmployee")} />
              )}
            />
          </Field>
        ) : null}
        <Field label={t("time-off.label.type")} required error={errors.typeId?.message}>
          <Controller
            control={control}
            name="typeId"
            render={({ field }) => (
              <Select
                placeholder={t("time-off.form.selectType")}
                options={activeTypes.map((type) => ({ value: type.id, label: type.name }))}
                value={field.value}
                onValueChange={field.onChange}
                onBlur={field.onBlur}
              />
            )}
          />
        </Field>

        <div className="flex flex-col gap-4">
          <Controller
            control={control}
            name="mode"
            render={({ field }) => (
              <RadioCardGroup aria-label={t("time-off.label.duration")} columns={2} value={field.value} onValueChange={field.onChange}>
                {DURATION_MODES.map((value) => (
                  // Uzbek labels are a touch longer than the reference; keep the card single-line without changing its size.
                  <RadioCard key={value} value={value} className="px-4" label={<span className="whitespace-nowrap">{tEnum("time-off.durationMode", value)}</span>} />
                ))}
              </RadioCardGroup>
            )}
          />
          <Field error={errors.from?.message ?? errors.to?.message}>
            <div className={mode === "multiple" ? "grid grid-cols-2 gap-4" : "grid grid-cols-1"}>
              <Controller
                control={control}
                name="from"
                render={({ field }) => <DatePicker value={field.value || null} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />}
              />
              {mode === "multiple" ? (
                <Controller
                  control={control}
                  name="to"
                  render={({ field }) => (
                    <DatePicker id="time-off-to" value={field.value || null} onChange={(v) => field.onChange(v ?? "")} onBlur={field.onBlur} />
                  )}
                />
              ) : null}
            </div>
          </Field>
        </div>

        <Field label={t("common.label.note")} error={errors.note?.message}>
          <Input placeholder={t("time-off.form.notePlaceholder")} {...register("note")} />
        </Field>

        <Field label={t("time-off.label.attachment")} hint={t("time-off.form.attachmentHint")} error={errors.attachment?.message}>
          <Controller
            control={control}
            name="attachment"
            render={({ field }) => (
              <FileField
                accept=".pdf,.docx,.png,.jpeg,.jpg"
                maxSizeMb={5}
                placeholder={t("time-off.form.uploadAttachment")}
                value={field.value}
                onChange={field.onChange}
                fileName={request?.attachmentName}
              />
            )}
          />
        </Field>

        <Field label={t("time-off.label.assignee")} error={errors.assigneeId?.message}>
          <Controller
            control={control}
            name="assigneeId"
            render={({ field }) => <MemberSearch value={field.value} onChange={field.onChange} onBlur={field.onBlur} />}
          />
        </Field>
      </FormGrid>
    </Drawer>
  );
}
