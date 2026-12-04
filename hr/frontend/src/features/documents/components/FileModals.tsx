import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { toast } from "sonner";
import { Button, Field, Input, Modal } from "@/components/ui";
import { KeyValueGrid } from "@/components/shared";
import { tEnum, useT } from "@/i18n";
import { employeeById } from "@/data/people";
import { formatDate } from "@/lib/format";
import type { DocumentFile } from "../data/types";
import { useRenameFile } from "../api/hooks";
import { FileKindIcon, formatSize, saveFile } from "./file-utils";

/** No reference: rename a file (kebab menu action). */
export function RenameFileModal({ file, onClose }: { file: DocumentFile | null; onClose: () => void }) {
  const t = useT();
  const rename = useRenameFile();
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (file) {
      setName(file.name);
      setError(null);
    }
  }, [file]);

  const submit = () => {
    if (!file) return;
    const next = name.trim();
    if (!next) {
      setError(t("documents.rename.nameRequired"));
      return;
    }
    rename.mutate(
      { id: file.id, name: next },
      {
        onSuccess: () => {
          toast.success(t("documents.toast.fileRenamed"), { description: t("documents.toast.fileRenamedDescription", { name: next }) });
          onClose();
        },
        onError: (err) => toast.error(t("documents.toast.fileRenameFailed"), { description: err.message }),
      },
    );
  };

  return (
    <Modal
      open={Boolean(file)}
      onOpenChange={(open) => !open && !rename.isPending && onClose()}
      title={t("documents.rename.title")}
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={rename.isPending}>
            {t("common.action.cancel")}
          </Button>
          <Button type="submit" loading={rename.isPending}>
            {t("common.action.save")}
          </Button>
        </>
      }
    >
      <Field label={t("common.label.name")} required error={error}>
        <Input value={name} onChange={(event) => setName(event.target.value)} autoComplete="off" />
      </Field>
    </Modal>
  );
}

/** A PDF or a picture shown in place, straight from the server (`?inline=1`: framed by this site only). */
function FilePreview({ file }: { file: DocumentFile }) {
  const t = useT();
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [file.id]);
  const src = `/api/hr/documents/files/${encodeURIComponent(file.id)}/download?inline=1`;
  if (failed) return <p className="text-sm font-medium text-ink-3">{t("documents.preview.failed")}</p>;
  if (file.kind === "image") {
    return <img src={src} alt={file.name} onError={() => setFailed(true)} className="max-h-[55vh] w-full rounded-control border border-line object-contain" />;
  }
  if (file.kind === "pdf") {
    return <iframe src={src} title={file.name} className="h-[55vh] w-full rounded-control border border-line" />;
  }
  return null;
}

/** No reference: the green "view" action opens the file's details, with a PDF or a picture shown in place. */
export function FileDetailsModal({ file, onClose }: { file: DocumentFile | null; onClose: () => void }) {
  const t = useT();
  const uploader = employeeById(file?.uploadedById);
  return (
    <Modal
      open={Boolean(file)}
      onOpenChange={(open) => !open && onClose()}
      size={file && (file.kind === "pdf" || file.kind === "image") ? "xl" : "md"}
      title={t("documents.details.title")}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.action.close")}
          </Button>
          <Button leadingIcon={<Download />} onClick={() => file && void saveFile(file.id, file.name)}>
            {t("common.action.download")}
          </Button>
        </>
      }
    >
      {file ? (
        <div className="flex flex-col gap-5">
          <div className="flex items-center gap-3 rounded-control border border-line px-4 py-3">
            <FileKindIcon kind={file.kind} className="size-6 text-ink-2" />
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-ink">{file.name}</p>
              <p className="text-xs font-medium text-ink-3">{formatSize(file.sizeBytes)}</p>
            </div>
          </div>
          <FilePreview file={file} />
          <KeyValueGrid
            columns={1}
            items={[
              { label: t("common.label.type"), value: tEnum("documents.kind", file.kind) },
              { label: t("documents.details.uploadedBy"), value: uploader?.name ?? "-" },
              { label: t("documents.details.uploadedOn"), value: formatDate(file.uploadedAt) },
            ]}
          />
        </div>
      ) : null}
    </Modal>
  );
}
