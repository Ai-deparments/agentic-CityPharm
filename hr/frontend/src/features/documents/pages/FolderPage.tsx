import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { Download, Eye, FileUp, LayoutGrid, List, MoreVertical, Pencil, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  Button,
  Card,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  IconButton,
  SegmentedControl,
  Skeleton,
} from "@/components/ui";
import { ConfirmDialog, DataTable, EmptyState, Page, PageHeader, type DataTableColumn } from "@/components/shared";
import { t, useT } from "@/i18n";
import type { DocumentFile } from "../data/types";
import { useDeleteFile, useFiles, useFolder } from "../api/hooks";
import { FileGrid } from "../components/FileGrid";
import { FileDetailsModal, RenameFileModal } from "../components/FileModals";
import { UploadDrawer } from "../components/UploadDrawer";
import { FileKindIcon, formatSize, saveFile, saveFolder } from "../components/file-utils";

type View = "list" | "grid";

const ROOT = [{ label: t("documents.folder.breadcrumbRoot"), to: "/documents" }];

/** Frames 78 (empty) and 79 (file list): folder detail with breadcrumb, Download / Upload File, file table. */
export function FolderPage() {
  const t = useT();
  const { folderId = "" } = useParams();
  const navigate = useNavigate();
  const folderQuery = useFolder(folderId);
  const filesQuery = useFiles(folderId);
  const remove = useDeleteFile();

  const [view, setView] = useState<View>("list");
  const [uploading, setUploading] = useState(false);
  const [viewing, setViewing] = useState<DocumentFile | null>(null);
  const [renaming, setRenaming] = useState<DocumentFile | null>(null);
  const [deleting, setDeleting] = useState<DocumentFile | null>(null);

  const folder = folderQuery.data ?? null;
  const files = filesQuery.data ?? [];
  const loading = folderQuery.isLoading || filesQuery.isLoading;

  if (!folderQuery.isLoading && !folder) {
    return (
      <Page>
        <Card>
          <PageHeader title={t("documents.folder.notFoundTitle")} breadcrumb={[...ROOT, { label: t("documents.folder.notFoundCrumb") }]} />
          <EmptyState
            className="mt-6"
            size="lg"
            framed
            title={t("documents.folder.notFoundBodyTitle")}
            description={t("documents.folder.notFoundBodyDescription")}
            action={<Button onClick={() => navigate("/documents")}>{t("documents.folder.backToDocuments")}</Button>}
          />
        </Card>
      </Page>
    );
  }

  const downloadAll = () => {
    if (files.length === 0) {
      toast.info(t("documents.toast.nothingToDownload"), { description: t("documents.toast.nothingToDownloadDescription") });
      return;
    }
    if (folder) void saveFolder(folder.id, folder.name);
  };

  const menu = (file: DocumentFile) => (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <IconButton variant="ghost" aria-label={t("documents.file.actionsFor", { name: file.name })}>
          <MoreVertical />
        </IconButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuItem icon={<Eye />} onSelect={() => setViewing(file)}>
          {t("common.action.view")}
        </DropdownMenuItem>
        <DropdownMenuItem icon={<Pencil />} onSelect={() => setRenaming(file)}>
          {t("documents.menu.rename")}
        </DropdownMenuItem>
        <DropdownMenuItem icon={<Download />} onSelect={() => void saveFile(file.id, file.name)}>
          {t("common.action.download")}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={() => setDeleting(file)}>
          {t("common.action.delete")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );

  const columns: DataTableColumn<DocumentFile>[] = [
    {
      id: "name",
      header: t("common.label.name"),
      accessor: "name",
      cell: (f) => (
        <span className="flex items-center gap-2.5 font-medium text-ink">
          <FileKindIcon kind={f.kind} className="size-4 shrink-0 text-ink-3" />
          <span className="truncate">{f.name}</span>
        </span>
      ),
    },
    { id: "size", header: t("documents.table.size"), accessor: "sizeBytes", sortable: false, width: 220, cell: (f) => <span className="whitespace-nowrap">{formatSize(f.sizeBytes)}</span> },
    {
      id: "actions",
      header: t("common.label.action"),
      align: "right",
      width: 160,
      cell: (f) => (
        <span className="flex justify-end gap-2">
          <IconButton tone="view" aria-label={t("documents.file.view", { name: f.name })} onClick={() => setViewing(f)}>
            <Eye />
          </IconButton>
          <IconButton tone="edit" aria-label={t("documents.file.download", { name: f.name })} onClick={() => void saveFile(f.id, f.name)}>
            <Download />
          </IconButton>
          <IconButton tone="delete" aria-label={t("documents.file.delete", { name: f.name })} onClick={() => setDeleting(f)}>
            <Trash2 />
          </IconButton>
        </span>
      ),
    },
  ];

  const uploadButton = (label: string) => (
    <Button leadingIcon={<FileUp />} onClick={() => setUploading(true)}>
      {label}
    </Button>
  );

  const isEmpty = !loading && files.length === 0;

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <PageHeader
          title={folder ? folder.name : <Skeleton className="h-7 w-48" />}
          breadcrumb={[...ROOT, { label: folder?.name ?? "…" }]}
          actions={
            <>
              {!isEmpty ? (
                <SegmentedControl
                  variant="icon"
                  aria-label={t("documents.list.viewAria")}
                  value={view}
                  onValueChange={setView}
                  options={[
                    { value: "list", icon: <List />, ariaLabel: t("documents.list.viewList") },
                    { value: "grid", icon: <LayoutGrid />, ariaLabel: t("documents.list.viewGrid") },
                  ]}
                />
              ) : null}
              <Button variant="secondary" leadingIcon={<Download />} onClick={downloadAll}>
                {t("common.action.download")}
              </Button>
              {uploadButton(t("common.action.uploadFile"))}
            </>
          }
        />

        {filesQuery.isError ? (
          <EmptyState
            title={t("documents.error.filesTitle")}
            description={t("documents.error.filesDescription")}
            action={
              <Button variant="secondary" onClick={() => filesQuery.refetch()}>
                {t("common.action.tryAgain")}
              </Button>
            }
          />
        ) : isEmpty ? (
          <EmptyState size="lg" framed title={t("documents.folder.emptyTitle")} description={t("documents.folder.emptyDescription")} action={uploadButton(t("common.action.uploadFile"))} />
        ) : view === "grid" ? (
          <FileGrid files={files} loading={loading} onOpen={setViewing} menu={menu} />
        ) : (
          <DataTable columns={columns} data={files} loading={loading} defaultPageSize={10} pageSizeOptions={[10, 20, 50]} entityLabel={t("documents.folder.entity")} aria-label={t("documents.folder.tableAria")} />
        )}
      </Card>

      <UploadDrawer open={uploading} onOpenChange={setUploading} folderId={folderId} folderName={folder?.name ?? t("documents.folder.thisFolder")} />
      <FileDetailsModal file={viewing} onClose={() => setViewing(null)} />
      <RenameFileModal file={renaming} onClose={() => setRenaming(null)} />
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(o) => !o && !remove.isPending && setDeleting(null)}
        title={t("documents.confirm.deleteFileTitle")}
        description={deleting ? t("documents.confirm.deleteFileDescription", { name: deleting.name, folder: folder?.name ?? t("documents.folder.thisFolder") }) : undefined}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("documents.toast.fileDeleted"), { description: t("documents.toast.fileDeletedDescription", { name: deleting.name }) });
              setDeleting(null);
            },
            onError: (error) => toast.error(t("documents.toast.fileDeleteFailed"), { description: error.message }),
          })
        }
      />
    </Page>
  );
}
