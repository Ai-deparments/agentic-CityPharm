import { useState, type ReactNode } from "react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { useT } from "@/i18n";
import { useDeleteCandidate, useMoveCandidate, useStages } from "../api/hooks";
import { candidateName, type Candidate } from "../data/types";
import { stageName } from "../data/helpers";
import { CandidateDrawer } from "./CandidateDrawer";
import { CandidateFormDrawer } from "./CandidateFormDrawer";
import { SendEmailDrawer } from "./SendEmailDrawer";
import { UploadCvDrawer } from "./UploadCvDrawer";

/**
 * Everything a candidate list can do with a row / card: open the detail drawer, edit, add, bulk upload,
 * send an email, move stage, delete. Shared by the job detail page and the Candidates page.
 */
export function useCandidateActions(jobId?: string) {
  const t = useT();
  const stages = useStages();
  const move = useMoveCandidate();
  const remove = useDeleteCandidate();
  const [viewing, setViewing] = useState<Candidate | null>(null);
  const [viewOpen, setViewOpen] = useState(false);
  const [editing, setEditing] = useState<Candidate | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [emailing, setEmailing] = useState<Candidate | null>(null);
  const [emailOpen, setEmailOpen] = useState(false);
  const [deleting, setDeleting] = useState<Candidate | null>(null);

  const open = (candidate: Candidate) => {
    setViewing(candidate);
    setViewOpen(true);
  };
  const edit = (candidate: Candidate | null) => {
    setEditing(candidate);
    setFormOpen(true);
  };
  const email = (candidate: Candidate) => {
    setEmailing(candidate);
    setEmailOpen(true);
  };
  const moveTo = (candidate: Candidate, stageId: string) =>
    move.mutate(
      { id: candidate.id, toStageId: stageId },
      {
        onSuccess: () => toast.success(t("recruitment.candidate.moved", { name: candidateName(candidate), stage: stageName(stages.data, stageId) })),
        onError: () => toast.error(t("recruitment.candidate.moveError")),
      },
    );

  const overlays: ReactNode = (
    <>
      <CandidateDrawer candidateId={viewing?.id ?? null} open={viewOpen} onOpenChange={setViewOpen} onSendEmail={email} />
      <CandidateFormDrawer open={formOpen} onOpenChange={setFormOpen} jobId={jobId} candidate={editing} />
      <UploadCvDrawer open={uploadOpen} onOpenChange={setUploadOpen} jobId={jobId} />
      <SendEmailDrawer candidate={emailing} open={emailOpen} onOpenChange={setEmailOpen} />
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(next) => !next && setDeleting(null)}
        title={t("recruitment.candidate.deleteTitle")}
        description={t("recruitment.candidate.deleteDescription", { name: deleting ? candidateName(deleting) : t("recruitment.candidate.thisCandidate") })}
        loading={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              setDeleting(null);
              if (viewing?.id === deleting.id) setViewOpen(false);
              toast.success(t("recruitment.candidate.deleted"));
            },
            onError: () => toast.error(t("recruitment.candidate.deleteError")),
          })
        }
      />
    </>
  );

  return {
    stages: stages.data ?? [],
    stagesLoading: stages.isLoading,
    open,
    edit,
    addManually: () => edit(null),
    bulkUpload: () => setUploadOpen(true),
    email,
    moveTo,
    remove: setDeleting,
    overlays,
  };
}
