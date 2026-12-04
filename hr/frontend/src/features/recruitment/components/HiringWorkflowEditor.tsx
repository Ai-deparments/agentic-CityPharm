import { useState } from "react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/shared/dialogs";
import { useT } from "@/i18n";
import { useCreateStage, useDeleteStage, useRenameStage, useReorderStages, useStages } from "../api/hooks";
import type { Stage } from "../data/types";
import { NameModal } from "./NameModal";
import { StageList } from "./StageList";

export interface HiringWorkflowEditorProps {
  /** Controlled "New Stage" modal so the caller can own the trigger ("+ New Stage" button or "+" icon). */
  creating: boolean;
  onCreatingChange: (open: boolean) => void;
  className?: string;
}

/** The shared workflow list + its modals (used by Settings → Hiring Workflow and by Create Job step 2). */
export function HiringWorkflowEditor({ creating, onCreatingChange, className }: HiringWorkflowEditorProps) {
  const t = useT();
  const stages = useStages();
  const create = useCreateStage();
  const rename = useRenameStage();
  const remove = useDeleteStage();
  const reorder = useReorderStages();
  const [renaming, setRenaming] = useState<Stage | null>(null);
  const [deleting, setDeleting] = useState<Stage | null>(null);

  return (
    <>
      <StageList
        className={className}
        stages={stages.data ?? []}
        loading={stages.isLoading}
        onReorder={(ids) =>
          reorder.mutate(ids, {
            onSuccess: () => toast.success(t("recruitment.settings.orderUpdated")),
            onError: () => toast.error(t("recruitment.settings.orderError")),
          })
        }
        onRename={setRenaming}
        onDelete={setDeleting}
        onRole={(stage, role) =>
          rename.mutate(
            { id: stage.id, name: stage.name, role },
            {
              onSuccess: () => toast.success(t("recruitment.settings.roleSaved", { name: stage.name })),
              onError: () => toast.error(t("recruitment.settings.stageRenameError")),
            },
          )
        }
      />
      <NameModal
        open={creating}
        onOpenChange={onCreatingChange}
        title={t("recruitment.settings.newStage")}
        label={t("recruitment.settings.stageName")}
        placeholder={t("recruitment.settings.stagePlaceholder")}
        submitLabel={t("common.action.create")}
        loading={create.isPending}
        onSubmit={(name) =>
          create.mutate(name, {
            onSuccess: () => {
              onCreatingChange(false);
              toast.success(t("recruitment.settings.stageAdded", { name }));
            },
            onError: () => toast.error(t("recruitment.settings.stageCreateError")),
          })
        }
      />
      <NameModal
        open={Boolean(renaming)}
        onOpenChange={(open) => !open && setRenaming(null)}
        title={t("recruitment.settings.renameStage")}
        label={t("recruitment.settings.stageName")}
        initialValue={renaming?.name ?? ""}
        loading={rename.isPending}
        onSubmit={(name) =>
          renaming &&
          rename.mutate(
            { id: renaming.id, name },
            {
              onSuccess: () => {
                setRenaming(null);
                toast.success(t("recruitment.settings.stageRenamed"));
              },
              onError: () => toast.error(t("recruitment.settings.stageRenameError")),
            },
          )
        }
      />
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("recruitment.settings.stageDeleteTitle")}
        description={t("recruitment.settings.stageDeleteDescription", { name: deleting?.name ?? "" })}
        loading={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              setDeleting(null);
              toast.success(t("recruitment.settings.stageDeleted"));
            },
            onError: () => toast.error(t("recruitment.settings.stageDeleteError")),
          })
        }
      />
    </>
  );
}
