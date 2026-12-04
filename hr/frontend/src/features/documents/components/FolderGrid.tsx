import type { ReactNode } from "react";
import { Folder } from "lucide-react";
import { Avatar, Skeleton } from "@/components/ui";
import { useT } from "@/i18n";
import { employeeById } from "@/data/people";
import { formatDate } from "@/lib/format";
import type { FolderSummary } from "../data/types";
import { formatSize } from "./file-utils";

export interface FolderGridProps {
  folders: readonly FolderSummary[];
  loading?: boolean;
  onOpen: (folder: FolderSummary) => void;
  /** Kebab menu for a card. */
  menu: (folder: FolderSummary) => ReactNode;
}

/** No reference: card grid for the list / grid switch. */
export function FolderGrid({ folders, loading, onOpen, menu }: FolderGridProps) {
  const t = useT();
  if (loading) {
    return (
      <div className="grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-4" aria-busy>
        {Array.from({ length: 6 }, (_, i) => (
          <Skeleton key={i} shape="block" className="h-[172px] w-full" />
        ))}
      </div>
    );
  }
  return (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-4">
      {folders.map((folder) => {
        const owner = employeeById(folder.createdById);
        return (
          <li key={folder.id} className="group relative flex flex-col rounded-card border border-line bg-surface p-5 transition-shadow duration-150 hover:shadow-card">
            <button
              type="button"
              onClick={() => onOpen(folder)}
              className="flex flex-1 flex-col text-left outline-none after:absolute after:inset-0 after:rounded-card focus-visible:after:shadow-focus"
            >
              <span className="grid size-11 place-items-center rounded-control bg-brand-soft text-brand">
                <Folder className="size-5" strokeWidth={1.75} aria-hidden />
              </span>
              <span className="mt-4 truncate text-base font-semibold text-ink">{folder.name}</span>
              <span className="mt-1 line-clamp-2 min-h-[32px] text-xs font-medium text-ink-3">{folder.description || t("documents.list.noDescription")}</span>
              <span className="mt-4 text-xs font-medium text-ink-2">
                {t("documents.list.fileCount", { count: folder.fileCount })} · {formatSize(folder.totalBytes)}
              </span>
            </button>
            <div className="mt-4 flex items-center justify-between gap-2 border-t border-line pt-3">
              <span className="flex min-w-0 items-center gap-2 text-xs font-medium text-ink-2">
                {owner ? <Avatar name={owner.name} tint={owner.avatarTint} size="xs" /> : null}
                <span className="truncate">{formatDate(folder.createdAt)}</span>
              </span>
              <span className="relative z-10">{menu(folder)}</span>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
