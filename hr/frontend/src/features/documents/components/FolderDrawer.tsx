import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Button, Drawer, Field, Input } from "@/components/ui";
import { FormGrid } from "@/components/shared";
import { t, useT } from "@/i18n";
import type { DocumentFolder } from "../data/types";
import { useCreateFolder, useUpdateFolder } from "../api/hooks";

const schema = z.object({
  name: z
    .string()
    .trim()
    .min(1, t("documents.folderDrawer.nameRequired"))
    .max(60, t("common.validation.maxLength", { max: 60 })),
  description: z.string().trim().max(200, t("common.validation.maxLength", { max: 200 })),
});
type FormValues = z.infer<typeof schema>;

export interface FolderDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** When set the drawer renames / edits that folder instead of creating one. */
  folder?: DocumentFolder | null;
}

/** Frame 80: "Add New Folder" — Name*, Description; Cancel / Create. Also used for Rename (no reference). */
export function FolderDrawer({ open, onOpenChange, folder }: FolderDrawerProps) {
  const t = useT();
  const create = useCreateFolder();
  const update = useUpdateFolder();
  const editing = Boolean(folder);
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { name: "", description: "" } });

  useEffect(() => {
    if (open) reset({ name: folder?.name ?? "", description: folder?.description ?? "" });
  }, [open, folder, reset]);

  const pending = create.isPending || update.isPending;

  const submit = handleSubmit((values) => {
    if (folder) {
      update.mutate(
        { id: folder.id, patch: values },
        {
          onSuccess: () => {
            toast.success(t("documents.toast.folderUpdated"), { description: t("documents.toast.folderUpdatedDescription", { name: values.name }) });
            onOpenChange(false);
          },
          onError: (error) => toast.error(t("documents.toast.folderUpdateFailed"), { description: error.message }),
        },
      );
      return;
    }
    create.mutate(values, {
      onSuccess: () => {
        toast.success(t("documents.toast.folderCreated"), { description: t("documents.toast.folderCreatedDescription", { name: values.name }) });
        onOpenChange(false);
      },
      onError: (error) => toast.error(t("documents.toast.folderCreateFailed"), { description: error.message }),
    });
  });

  return (
    <Drawer
      open={open}
      onOpenChange={(next) => !pending && onOpenChange(next)}
      title={editing ? t("documents.folderDrawer.editTitle") : t("documents.folderDrawer.createTitle")}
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
        <Field label={t("common.label.name")} required error={errors.name?.message}>
          <Input placeholder={t("documents.folderDrawer.namePlaceholder")} autoComplete="off" {...register("name")} />
        </Field>
        <Field label={t("common.label.description")} error={errors.description?.message}>
          <Input placeholder={t("documents.folderDrawer.descriptionPlaceholder")} autoComplete="off" {...register("description")} />
        </Field>
      </FormGrid>
    </Drawer>
  );
}
