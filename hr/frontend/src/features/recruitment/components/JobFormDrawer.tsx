import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { EMPLOYMENT_TYPES, type EmploymentType } from "@/data/people";
import { namesOf, useDirectory } from "@/lib/directory";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { IconButton } from "@/components/ui/icon-button";
import { Input, SearchInput } from "@/components/ui/input";
import { Popover, PopoverAnchor, PopoverContent } from "@/components/ui/popover";
import { Select, toOptions } from "@/components/ui/select";
import { Stepper } from "@/components/ui/stepper";
import { RichTextEditor } from "@/components/shared/rich-text-editor";
import { t, tEnum, useT } from "@/i18n";
import { useCreateJob, useStages, useUpdateJob } from "../api/hooks";
import type { Job } from "../data/types";
import { HiringWorkflowEditor } from "./HiringWorkflowEditor";

const schema = z.object({
  title: z.string().trim().min(2, t("common.validation.required")),
  employmentType: z.string().min(1, t("recruitment.jobForm.validation.type")),
  department: z.string().min(1, t("recruitment.jobForm.validation.department")),
  office: z.string().min(1, t("recruitment.jobForm.validation.office")),
  quantity: z.coerce
    .number({ message: t("recruitment.jobForm.validation.number") })
    .int(t("recruitment.jobForm.validation.integer"))
    .min(1, t("recruitment.jobForm.validation.minQuantity")),
  closingDate: z.string().nullable(),
  description: z.string().min(1, t("common.validation.required")),
});
type Values = z.input<typeof schema>;
type Output = z.output<typeof schema>;

const STEPS = [{ label: t("recruitment.jobForm.step1") }, { label: t("recruitment.jobForm.step2") }];
const EMPLOYMENT_OPTIONS = EMPLOYMENT_TYPES.map((value) => ({ value, label: tEnum("common.employmentType", value) }));

export interface JobFormDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** When set, the drawer edits this job instead of creating one. */
  job?: Job | null;
  onCreated?: (job: Job) => void;
}

/** "Create New Job" two-step drawer (frames 66–68); also used as "Edit Job" from the card kebab / detail pencil. */
export function JobFormDrawer({ open, onOpenChange, job, onCreated }: JobFormDrawerProps) {
  const directory = useDirectory();
  const DEPARTMENTS = namesOf(directory.departments);
  const OFFICES = namesOf(directory.offices);
  const t = useT();
  const editing = Boolean(job);
  const [step, setStep] = useState(0);
  const [team, setTeam] = useState<string[]>([]);
  const [creatingStage, setCreatingStage] = useState(false);
  const stages = useStages();
  const createJob = useCreateJob();
  const updateJob = useUpdateJob();
  const pending = createJob.isPending || updateJob.isPending;

  const defaults = useMemo<Values>(
    () => ({
      title: job?.title ?? "",
      employmentType: job?.employmentType ?? "",
      department: job?.department ?? "",
      office: job?.office ?? "",
      quantity: job?.quantity ?? "",
      closingDate: job?.closingDate ?? null,
      description: job?.description ?? "",
    }),
    [job],
  );
  const form = useForm<Values, unknown, Output>({ resolver: zodResolver(schema), defaultValues: defaults, mode: "onTouched" });
  const { register, control, handleSubmit, reset, formState } = form;

  useEffect(() => {
    if (open) {
      reset(defaults);
      setStep(0);
      setTeam(job?.hiringTeamIds ?? []);
    }
  }, [open, defaults, job, reset]);

  const goNext = handleSubmit(() => setStep(1));

  const submit = handleSubmit((values) => {
    const input = {
      title: values.title,
      employmentType: values.employmentType as EmploymentType,
      department: values.department,
      office: values.office,
      quantity: values.quantity,
      closingDate: values.closingDate,
      description: values.description,
      hiringTeamIds: team,
      stageIds: (stages.data ?? []).map((s) => s.id),
    };
    if (job) {
      updateJob.mutate(
        { id: job.id, patch: input },
        {
          onSuccess: () => {
            onOpenChange(false);
            toast.success(t("recruitment.jobForm.updated"));
          },
          onError: () => toast.error(t("recruitment.jobForm.saveError")),
        },
      );
    } else {
      createJob.mutate(input, {
        onSuccess: (created) => {
          onOpenChange(false);
          toast.success(t("recruitment.jobForm.created"));
          onCreated?.(created);
        },
        onError: () => toast.error(t("recruitment.jobForm.saveError")),
      });
    }
  });

  return (
    <Drawer
      open={open}
      onOpenChange={(next) => !pending && onOpenChange(next)}
      size="lg"
      title={editing ? t("recruitment.jobForm.editTitle") : t("recruitment.jobForm.createTitle")}
      headerExtra={t("recruitment.jobForm.stepOf", { step: step + 1 })}
      subheader={<Stepper steps={STEPS} current={step} onStepClick={setStep} />}
      onSubmit={(event) => {
        event.preventDefault();
        if (step === 0) void goNext();
        else void submit();
      }}
      footer={
        <>
          <Button variant="secondary" onClick={() => (step === 0 ? onOpenChange(false) : setStep(0))} disabled={pending}>
            {t("common.action.back")}
          </Button>
          <Button type="submit" loading={pending}>
            {step === 0 ? t("common.action.next") : editing ? t("common.action.save") : t("common.action.create")}
          </Button>
        </>
      }
    >
      {step === 0 ? (
        <div className="grid grid-cols-6 items-start gap-x-6 gap-y-7">
          <Field label={t("recruitment.jobForm.title")} required error={formState.errors.title?.message} className="col-span-full">
            <Input placeholder={t("recruitment.jobForm.titlePlaceholder")} {...register("title")} />
          </Field>
          <Field label={t("recruitment.jobForm.employmentType")} required error={formState.errors.employmentType?.message} className="col-span-2">
            <Controller
              control={control}
              name="employmentType"
              render={({ field }) => <Select options={EMPLOYMENT_OPTIONS} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("recruitment.jobForm.selectType")} />}
            />
          </Field>
          <Field label={t("common.label.department")} required error={formState.errors.department?.message} className="col-span-2">
            <Controller
              control={control}
              name="department"
              render={({ field }) => <Select options={toOptions(DEPARTMENTS)} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("recruitment.jobForm.selectDepartment")} />}
            />
          </Field>
          <Field label={t("common.label.office")} required error={formState.errors.office?.message} className="col-span-2">
            <Controller
              control={control}
              name="office"
              render={({ field }) => <Select options={toOptions(OFFICES)} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("recruitment.jobForm.selectOffice")} />}
            />
          </Field>
          <Field label={t("recruitment.jobForm.quantity")} required error={formState.errors.quantity?.message} className="col-span-3">
            <Input type="number" min={1} placeholder="0" {...register("quantity")} />
          </Field>
          <Field label={t("recruitment.jobForm.closingDate")} error={formState.errors.closingDate?.message} className="col-span-3">
            <Controller control={control} name="closingDate" render={({ field }) => <DatePicker value={field.value} onChange={field.onChange} onBlur={field.onBlur} />} />
          </Field>
          <Field label={t("common.label.description")} required error={formState.errors.description?.message} className="col-span-full">
            <Controller
              control={control}
              name="description"
              render={({ field }) => <RichTextEditor value={field.value} onChange={field.onChange} onBlur={field.onBlur} placeholder={t("recruitment.jobForm.descriptionPlaceholder")} minHeight={200} className="[&_p+p]:mt-4!" />}
            />
          </Field>
        </div>
      ) : (
        <div className="flex flex-col gap-8">
          <section>
            <h3 className="text-lg font-semibold text-ink">{t("recruitment.jobForm.inviteMember")}</h3>
            <TeamPicker value={team} onChange={setTeam} />
          </section>
          <section>
            <div className="flex items-center justify-between gap-4">
              <h3 className="text-lg font-semibold text-ink">{t("recruitment.jobForm.workflow")}</h3>
              <IconButton variant="ghost" size="md" aria-label={t("recruitment.jobForm.addStage")} onClick={() => setCreatingStage(true)}>
                <Plus />
              </IconButton>
            </div>
            <HiringWorkflowEditor creating={creatingStage} onCreatingChange={setCreatingStage} className="mt-3" />
          </section>
        </div>
      )}
    </Drawer>
  );
}

/** "Search name or email address" + selected member rows with a gray trash (frame 68). Suggestions come from @/data/people. */
function TeamPicker({ value, onChange }: { value: string[]; onChange: (ids: string[]) => void }) {
  const directory = useDirectory();
  const EMPLOYEES = directory.employees;
  const t = useT();
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const suggestions = q
    ? EMPLOYEES.filter((e) => !value.includes(e.id) && `${e.name} ${e.email}`.toLowerCase().includes(q)).slice(0, 6)
    : [];
  const members = value.map((id) => EMPLOYEES.find((e) => e.id === id)).filter((e): e is (typeof EMPLOYEES)[number] => Boolean(e));
  return (
    <div className="mt-4">
      <Popover open={suggestions.length > 0}>
        <PopoverAnchor asChild>
          <div>
            <SearchInput placeholder={t("recruitment.jobForm.searchMember")} value={query} onValueChange={setQuery} aria-label={t("recruitment.jobForm.searchMemberAria")} />
          </div>
        </PopoverAnchor>
        <PopoverContent
          padding="sm"
          align="start"
          className="w-[var(--radix-popover-trigger-width)] min-w-[320px]"
          onOpenAutoFocus={(event) => event.preventDefault()}
          onInteractOutside={() => setQuery("")}
        >
          <ul role="listbox" aria-label={t("recruitment.jobForm.suggestedMembers")} className="flex flex-col gap-0.5">
            {suggestions.map((e) => (
              <li key={e.id}>
                <button
                  type="button"
                  role="option"
                  aria-selected={false}
                  onClick={() => {
                    onChange([...value, e.id]);
                    setQuery("");
                  }}
                  className="flex w-full items-center gap-3 rounded-sm px-3 py-2 text-left outline-none transition-colors duration-150 hover:bg-subtle focus-visible:bg-subtle"
                >
                  <Avatar name={e.name} tint={e.avatarTint} size="sm" />
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-semibold text-ink">{e.name}</span>
                    <span className="block truncate text-xs font-medium text-ink-3">
                      {e.email} · {e.jobTitle}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </PopoverContent>
      </Popover>
      {members.length > 0 ? (
        <ul className="mt-2 flex flex-col">
          {members.map((e, index) => (
            <li key={e.id} className="flex h-14 items-center gap-3 pl-1">
              <Avatar name={e.name} tint={e.avatarTint} size="sm" />
              <span className="min-w-0 flex-1 truncate text-sm">
                <span className="font-semibold text-ink">{e.name}</span>
                <span className="ml-2 text-xs font-medium text-ink-3">{e.email}</span>
                {/* the first of the team meets the candidates unless HR picks someone else (01.12) */}
                {index === 0 ? <span className="ml-2 text-xs font-semibold text-brand">{t("recruitment.jobForm.defaultHost")}</span> : null}
              </span>
              <IconButton variant="ghost" size="md" aria-label={t("recruitment.jobForm.removeMember", { name: e.name })} className="text-ink-3" onClick={() => onChange(value.filter((id) => id !== e.id))}>
                <Trash2 />
              </IconButton>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-3 text-xs font-medium text-ink-3">{t("recruitment.jobForm.noMembers")}</p>
      )}
    </div>
  );
}
