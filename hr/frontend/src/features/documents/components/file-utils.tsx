import { FileImage, FileSpreadsheet, FileText, File as FileIcon } from "lucide-react";
import { toast } from "sonner";
import { t } from "@/i18n";
import { formatNumber } from "@/lib/format";
import type { FileKind } from "../data/types";
import { downloadFile, downloadFolder } from "../api/documents";

const MB = 1024 * 1024;

/** "22 MB", "1,5 MB" — uz-UZ decimal comma via formatNumber; values unchanged. */
export const formatSize = (bytes: number) => {
  if (bytes <= 0) return t("documents.size.zero");
  if (bytes < MB) return t("documents.size.kb", { value: formatNumber(Math.max(1, Math.round(bytes / 1024))) });
  const mb = bytes / MB;
  return t("documents.size.mb", { value: formatNumber(Number.isInteger(mb) ? mb : Number(mb.toFixed(1))) });
};

export function FileKindIcon({ kind, className }: { kind: FileKind; className?: string }) {
  const props = { className, strokeWidth: 1.75, "aria-hidden": true } as const;
  switch (kind) {
    case "image":
      return <FileImage {...props} />;
    case "sheet":
      return <FileSpreadsheet {...props} />;
    case "pdf":
    case "doc":
      return <FileText {...props} />;
    default:
      return <FileIcon {...props} />;
  }
}

/** Saves a file to the person's computer; a failure (gone, no access, no bytes on the server) is said in a toast. */
export async function saveFile(id: string, name: string) {
  try {
    await downloadFile(id, name);
  } catch (error) {
    toast.error(t("documents.toast.downloadFailed", { name }), { description: error instanceof Error ? error.message : undefined });
  }
}

/** Saves the whole folder as one zip made on the server. */
export async function saveFolder(id: string, name: string) {
  try {
    await downloadFolder(id, name);
  } catch (error) {
    toast.error(t("documents.toast.downloadFailed", { name: `${name}.zip` }), { description: error instanceof Error ? error.message : undefined });
  }
}
