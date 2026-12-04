import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { FormGrid } from "@/components/shared/page";
import { FileField } from "@/components/shared/upload";
import { t, useT } from "@/i18n";
import { useQueryClient } from "@tanstack/react-query";
import { recruitmentKeys, useCreateCandidate, useJobs, useTags, useUpdateCandidate } from "../api/hooks";
import { uploadCandidateFile, type CandidateFileKind } from "../api/recruitment-api";
import type { Candidate } from "../data/types";

const schema = z.object({
  firstName: z.string().trim().min(1, t("common.validation.required")),
  lastName: z.string().trim().min(1, t("common.validation.required")),
  email: z.string().trim().email(t("common.validation.email")),
  phone: z.string().trim().min(6, t("recruitment.candidateForm.validation.phone")),
  jobId: z.string().min(1, t("recruitment.candidateForm.selectJob")),
  sourceId: z.string(),
  coverLetter: z.string(),
});
type Values = z.infer<typeof schema>;

const ACCEPT = ".pdf,.docx,.png,.jpg,.jpeg";

export interface CandidateFormDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Preselects the job (job detail page) and hides nothing — the select stays visible but filled. */
  jobId?: string;
  /** Edit mode. */
  candidate?: Candidate | null;
}

/** "New Candidate" drawer (frame 71): three upload fields, name, email, phone, job, source, cover letter. Also the edit form. */
export function CandidateFormDrawer({ open, onOpenChange, jobId, candidate }: CandidateFormDrawerProps) {
  const t = useT();
  const hint = t("recruitment.candidateForm.fileHint");
  const editing = Boolean(candidate);
  const jobs = useJobs();
  const sources = useTags("SOURCE");
  const create = useCreateCandidate();
  const update = useUpdateCandidate();
  const client = useQueryClient();
  const [uploading, setUploading] = useState(false);
  const pending = create.isPending || update.isPending || uploading;
  const [cv, setCv] = useState<File | null>(null);
  const [photo, setPhoto] = useState<File | null>(null);
  const [attachment, setAttachment] = useState<File | null>(null);

  const defaults = useMemo<Values>(
    () => ({
      firstName: candidate?.firstName ?? "",
      lastName: candidate?.lastName ?? "",
      email: candidate?.email ?? "",
      phone: candidate?.phone ?? "",
      jobId: candidate?.jobId ?? jobId ?? "",
      sourceId: candidate?.sourceId ?? "",
      coverLetter: candidate?.coverLetter ?? "",
    }),
    [candidate, jobId],
  );
  const { register, control, handleSubmit, reset, formState } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: defaults, mode: "onTouched" });

  useEffect(() => {
    if (open) {
      reset(defaults);
      setCv(null);
      setPhoto(null);
      setAttachment(null);
    }
  }, [open, defaults, reset]);

  const jobOptions = (jobs.data ?? []).map((j) => ({ value: j.id, label: j.title, description: `${j.department} · ${j.office}` }));
  const sourceOptions = (sources.data ?? []).map((s) => ({ value: s.id, label: s.name }));

  /** The chosen files themselves, after the candidate is saved: one upload each; a refused one is said, the rest go on. */
  const sendFiles = async (id: string) => {
    const chosen: [CandidateFileKind, File | null][] = [["cv", cv], ["photo", photo], ["attachment", attachment]];
    setUploading(true);
    try {
      for (const [kind, file] of chosen) {
        if (!file) continue;
        try {
          await uploadCandidateFile(id, kind, file);
        } catch (error) {
          toast.error(t("recruitment.files.uploadError", { name: file.name }), { description: error instanceof Error ? error.message : undefined });
        }
      }
    } finally {
      setUploading(false);
      void client.invalidateQueries({ queryKey: recruitmentKeys.all });
    }
  };

  const submit = handleSubmit((values) => {
    // a newly chosen file's name is set by its upload (never a name without its bytes); the others keep theirs
    const kept = {
      cvName: cv ? undefined : candidate?.cvName ?? null,
      photoName: photo ? undefined : candidate?.photoName ?? null,
      attachmentName: attachment ? undefined : candidate?.attachmentName ?? null,
    };
    const named = Object.fromEntries(Object.entries(kept).filter(([, v]) => v !== undefined)) as Partial<Record<keyof typeof kept, string | null>>;
    if (candidate) {
      update.mutate(
        { id: candidate.id, patch: { ...values, sourceId: values.sourceId || null, ...named } },
        {
          onSuccess: async () => {
            await sendFiles(candidate.id);
            onOpenChange(false);
            toast.success(t("recruitment.candidateForm.updated"));
          },
          onError: () => toast.error(t("recruitment.candidateForm.saveError")),
        },
      );
    } else {
      const input = { ...values, sourceId: values.sourceId || null, cvName: null, photoName: null, attachmentName: null, ...named };
      create.mutate(input, {
        onSuccess: async (created) => {
          await sendFiles(created.id);
          onOpenChange(false);
          toast.success(t("recruitment.candidateForm.created", { name: `${created.firstName} ${created.lastName}` }));
        },
        onError: () => toast.error(t("recruitment.candidateForm.saveError")),
      });
    }
  });

  return (
    <Drawer
      open={open}
      onOpenChange={(next) => !pending && onOpenChange(next)}
      size="lg"
      title={editing ? t("recruitment.candidateForm.editTitle") : t("recruitment.candidateForm.newTitle")}
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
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
      <FormGrid columns={2}>
        <Field label={t("recruitment.candidateForm.uploadCv")} hint={hint}>
          <FileField placeholder={t("common.action.uploadFile")} accept={ACCEPT} maxSizeMb={5} value={cv} onChange={setCv} fileName={candidate?.cvName} />
        </Field>
        <Field label={t("recruitment.candidateForm.photo")} hint={hint}>
          <FileField placeholder={t("recruitment.candidateForm.uploadPhoto")} accept={ACCEPT} maxSizeMb={5} value={photo} onChange={setPhoto} fileName={candidate?.photoName} />
        </Field>
        <Field label={t("recruitment.candidateForm.attachment")} hint={hint} className="col-span-full">
          <FileField placeholder={t("recruitment.candidateForm.uploadAttachment")} accept={ACCEPT} maxSizeMb={5} value={attachment} onChange={setAttachment} fileName={candidate?.attachmentName} />
        </Field>
        <Field label={t("recruitment.candidateForm.firstName")} required error={formState.errors.firstName?.message}>
          <Input placeholder={t("recruitment.candidateForm.firstName")} {...register("firstName")} />
        </Field>
        <Field label={t("recruitment.candidateForm.lastName")} required error={formState.errors.lastName?.message}>
          <Input placeholder={t("recruitment.candidateForm.lastName")} {...register("lastName")} />
        </Field>
        <Field label={t("common.label.email")} required error={formState.errors.email?.message}>
          <Input type="email" placeholder="name@email.com" {...register("email")} />
        </Field>
        <Field label={t("common.label.phone")} required error={formState.errors.phone?.message}>
          <Input type="tel" placeholder="+998" {...register("phone")} />
        </Field>
        <Field label={t("recruitment.candidateForm.job")} required error={formState.errors.jobId?.message}>
          <Controller control={control} name="jobId" render={({ field }) => <Select options={jobOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("recruitment.candidateForm.selectJob")} disabled={jobs.isLoading} />} />
        </Field>
        <Field label={t("recruitment.candidateForm.source")}>
          <Controller control={control} name="sourceId" render={({ field }) => <Select options={sourceOptions} value={field.value} onValueChange={field.onChange} onBlur={field.onBlur} placeholder={t("recruitment.candidateForm.selectSource")} disabled={sources.isLoading} />} />
        </Field>
        <Field label={t("recruitment.candidateForm.coverLetter")} className="col-span-full">
          <Input placeholder={t("recruitment.candidateForm.coverLetterPlaceholder")} {...register("coverLetter")} />
        </Field>
      </FormGrid>
    </Drawer>
  );
}
