import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button, Drawer, Field } from "@/components/ui";
import { UploadDropzone } from "@/components/shared";
import { useT } from "@/i18n";
import { useUploadFiles } from "../api/hooks";

const ACCEPT = ".pdf,.docx,.xlsx,.png,.jpg,.jpeg";

export interface UploadDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  folderId: string;
  folderName: string;
}

/** No reference frame: "Upload File" opens a right drawer with the shared dropzone. Only file metadata is stored. */
export function UploadDrawer({ open, onOpenChange, folderId, folderName }: UploadDrawerProps) {
  const t = useT();
  const upload = useUploadFiles();
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setFiles([]);
      setError(null);
    }
  }, [open]);

  const submit = () => {
    if (files.length === 0) {
      setError(t("documents.upload.chooseAtLeastOne"));
      return;
    }
    upload.mutate(
      { folderId, files: files.map((f) => ({ name: f.name, sizeBytes: f.size, mimeType: f.type, file: f })) },
      {
        onSuccess: (created) => {
          toast.success(t("documents.toast.uploaded", { count: created.length }), { description: t("documents.toast.uploadedDescription", { folder: folderName }) });
          onOpenChange(false);
        },
        onError: (err) => toast.error(t("documents.toast.uploadFailed"), { description: err.message }),
      },
    );
  };

  return (
    <Drawer
      open={open}
      onOpenChange={(next) => !upload.isPending && onOpenChange(next)}
      title={t("common.action.uploadFile")}
      description={t("documents.upload.description", { folder: folderName })}
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={upload.isPending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={upload.isPending}>
            {t("common.action.upload")}
          </Button>
        </>
      }
    >
      <Field label={t("documents.upload.filesLabel")} required hint={t("documents.upload.filesHint")} error={error}>
        <UploadDropzone
          compact
          accept={ACCEPT}
          maxSizeMb={10}
          value={files}
          onChange={(next) => {
            setFiles(next);
            if (next.length > 0) setError(null);
          }}
          disabled={upload.isPending}
        />
      </Field>
    </Drawer>
  );
}
