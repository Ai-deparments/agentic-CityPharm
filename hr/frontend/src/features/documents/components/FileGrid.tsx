import type { ReactNode } from "react";
import { Skeleton } from "@/components/ui";
import { useT } from "@/i18n";
import { employeeById } from "@/data/people";
import { formatDate } from "@/lib/format";
import type { DocumentFile } from "../data/types";
import { FileKindIcon, formatSize } from "./file-utils";

export interface FileGridProps {
  files: readonly DocumentFile[];
  loading?: boolean;
  onOpen: (file: DocumentFile) => void;
  menu: (file: DocumentFile) => ReactNode;
}

/** No reference: card grid for files (list / grid switch). */
export function FileGrid({ files, loading, onOpen, menu }: FileGridProps) {
  const t = useT();
  if (loading) {
    return (
      <div className="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-4" aria-busy>
        {Array.from({ length: 8 }, (_, i) => (
          <Skeleton key={i} shape="block" className="h-[148px] w-full" />
        ))}
      </div>
    );
  }
  return (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-4">
      {files.map((file) => {
        const uploader = employeeById(file.uploadedById);
        return (
          <li key={file.id} className="relative flex flex-col rounded-card border border-line bg-surface p-5 transition-shadow duration-150 hover:shadow-card">
            <div className="flex items-start justify-between gap-2">
              <button
                type="button"
                onClick={() => onOpen(file)}
                className="grid size-11 place-items-center rounded-control bg-subtle text-ink-2 outline-none after:absolute after:inset-0 after:rounded-card focus-visible:after:shadow-focus"
                aria-label={t("documents.file.open", { name: file.name })}
              >
                <FileKindIcon kind={file.kind} className="size-5" />
              </button>
              <span className="relative z-10">{menu(file)}</span>
            </div>
            <p className="mt-4 truncate text-sm font-semibold text-ink" title={file.name}>
              {file.name}
            </p>
            <p className="mt-1 text-xs font-medium text-ink-3">
              {formatSize(file.sizeBytes)} · {formatDate(file.uploadedAt)}
            </p>
            <p className="mt-3 truncate text-xs font-medium text-ink-2">{uploader?.name ?? "-"}</p>
          </li>
        );
      })}
    </ul>
  );
}
