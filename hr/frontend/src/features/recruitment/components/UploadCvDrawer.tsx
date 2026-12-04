import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { UploadDropzone } from "@/components/shared/upload";
import { useT } from "@/i18n";
import { useBulkCreateCandidates, useJobs } from "../api/hooks";

export interface UploadCvDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Preselected job (job detail page). On the Candidates page a Job select is shown. */
  jobId?: string;
}

/** "Upload CV" bulk drawer (frame 72): one candidate is created per dropped file. */
export function UploadCvDrawer({ open, onOpenChange, jobId }: UploadCvDrawerProps) {
  const t = useT();
  const jobs = useJobs();
  const bulk = useBulkCreateCandidates();
  const [files, setFiles] = useState<File[]>([]);
  const [job, setJob] = useState(jobId ?? "");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setFiles([]);
      setJob(jobId ?? "");
      setError(null);
    }
  }, [open, jobId]);

  const submit = () => {
    if (!job) return setError(t("recruitment.uploadCv.validation.job"));
    if (files.length === 0) return setError(t("recruitment.uploadCv.validation.files"));
    setError(null);
    bulk.mutate(
      { files, jobId: job },
      {
        onSuccess: (created) => {
          onOpenChange(false);
          toast.success(t("recruitment.uploadCv.created", { count: created.length }));
        },
        onError: (err) => toast.error(t("recruitment.uploadCv.error"), { description: err instanceof Error ? err.message : undefined }),
      },
    );
  };

  return (
    <Drawer
      open={open}
      onOpenChange={(next) => !bulk.isPending && onOpenChange(next)}
      size="lg"
      title={t("recruitment.uploadCv.title")}
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={bulk.isPending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={bulk.isPending}>
            {t("common.action.create")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-7">
        {!jobId ? (
          <Field label={t("recruitment.candidateForm.job")} required error={!job ? error ?? undefined : undefined}>
            <Select options={(jobs.data ?? []).map((j) => ({ value: j.id, label: j.title, description: `${j.department} · ${j.office}` }))} value={job} onValueChange={setJob} placeholder={t("recruitment.candidateForm.selectJob")} />
          </Field>
        ) : null}
        <Field label={t("recruitment.uploadCv.field")} required error={job && files.length === 0 ? error ?? undefined : undefined} hint={t("recruitment.uploadCv.hint", { count: files.length })}>
          <UploadDropzone accept=".pdf,.docx" maxSizeMb={5} value={files} onChange={setFiles} className="[&>div:first-child]:min-h-[560px]" />
        </Field>
      </div>
    </Drawer>
  );
}
