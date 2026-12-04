import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { Calendar, Download, FileText, FolderOpen, LayoutGrid, List, MoreVertical, Pencil, Plus, Share2, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  Avatar,
  Button,
  Card,
  DateRangePicker,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  IconButton,
  SegmentedControl,
  type DateRangeValue,
} from "@/components/ui";
import { ConfirmDialog, DataTable, EmptyState, Page, PageHeader, PersonCell, type DataTableColumn } from "@/components/shared";
import { employeeById } from "@/data/people";
import { t, tEnum, useT } from "@/i18n";
import { formatDate } from "@/lib/format";
import type { FolderSummary } from "../data/types";
import { todayIso } from "../api/documents";
import { useDeleteFolder, useFolders } from "../api/hooks";
import { FolderDrawer } from "../components/FolderDrawer";
import { FolderGrid } from "../components/FolderGrid";
import { ShareModal, shareUnit } from "../components/ShareModal";
import { formatSize, saveFolder } from "../components/file-utils";

type View = "list" | "grid";

/** Default filter: from the oldest seed folder up to today, so a folder created right now is visible immediately. */
const defaultRange = (): DateRangeValue => ({ from: "2022-01-01", to: todayIso() });

const shareLabel = (folder: FolderSummary) => {
  const { scope, targets } = folder.share;
  if (scope === "everyone") return tEnum("documents.scope", scope);
  if (targets.length === 1) return targets[0] ?? tEnum("documents.scope", scope);
  return t("documents.share.count", { count: targets.length, unit: shareUnit(scope) });
};

/** Frame 77 (folder list) + frame 80 (Add New Folder drawer) + frame 81 (Share With modal). */
export function DocumentsPage() {
  const t = useT();
  const navigate = useNavigate();
  const [range, setRange] = useState<DateRangeValue | null>(defaultRange);
  const [view, setView] = useState<View>("list");
  const [creating, setCreating] = useState(false);
  const [renaming, setRenaming] = useState<FolderSummary | null>(null);
  const [sharing, setSharing] = useState<FolderSummary | null>(null);
  const [deleting, setDeleting] = useState<FolderSummary | null>(null);

  const params = useMemo(() => (range ? { from: range.from, to: range.to } : {}), [range]);
  const { data: folders = [], isLoading, isError, refetch } = useFolders(params);
  const remove = useDeleteFolder();

  const open = (folder: FolderSummary) => navigate(folder.id);

  const menu = (folder: FolderSummary) => (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <IconButton variant="ghost" aria-label={t("documents.list.actionsFor", { name: folder.name })} onClick={(event) => event.stopPropagation()}>
          <MoreVertical />
        </IconButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent onClick={(event) => event.stopPropagation()}>
        <DropdownMenuItem icon={<FolderOpen />} onSelect={() => open(folder)}>
          {t("documents.menu.open")}
        </DropdownMenuItem>
        <DropdownMenuItem icon={<Pencil />} onSelect={() => setRenaming(folder)}>
          {t("documents.menu.rename")}
        </DropdownMenuItem>
        <DropdownMenuItem icon={<Share2 />} onSelect={() => setSharing(folder)}>
          {t("documents.menu.share")}
        </DropdownMenuItem>
        <DropdownMenuItem icon={<Download />} onSelect={() => void saveFolder(folder.id, folder.name)}>
          {t("common.action.download")}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={() => setDeleting(folder)}>
          {t("common.action.delete")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );

  const columns: DataTableColumn<FolderSummary>[] = [
    {
      id: "name",
      header: t("common.label.name"),
      accessor: "name",
      cell: (f) => (
        <span className="flex items-center gap-2.5 font-medium text-ink">
          <FileText className="size-4 shrink-0 text-ink-3" strokeWidth={1.75} aria-hidden />
          <span className="truncate">{f.name}</span>
        </span>
      ),
    },
    {
      id: "createdBy",
      header: t("common.label.createdBy"),
      accessor: (f) => employeeById(f.createdById)?.name ?? "",
      cell: (f) => {
        const owner = employeeById(f.createdById);
        return owner ? <PersonCell name={owner.name} avatar={<Avatar name={owner.name} tint={owner.avatarTint} size="sm" />} /> : <span className="text-ink-3">-</span>;
      },
    },
    {
      id: "createdAt",
      header: t("common.label.createdDate"),
      accessor: "createdAt",
      sortable: false,
      cell: (f) => (
        <span className="flex items-center gap-2.5 whitespace-nowrap">
          <Calendar className="size-4 shrink-0 text-ink-3" strokeWidth={1.75} aria-hidden />
          {formatDate(f.createdAt)}
        </span>
      ),
    },
    {
      id: "description",
      header: t("common.label.description"),
      accessor: "description",
      cell: (f) => (f.description ? <span className="line-clamp-2 max-w-[210px] whitespace-normal leading-5">{f.description}</span> : <span>-</span>),
    },
    { id: "fileCount", header: t("documents.table.fileCount"), accessor: "fileCount", sortable: false },
    { id: "size", header: t("documents.table.size"), accessor: "totalBytes", sortable: false, cell: (f) => <span className="whitespace-nowrap">{formatSize(f.totalBytes)}</span> },
    {
      id: "share",
      header: t("documents.table.share"),
      accessor: (f) => shareLabel(f),
      sortable: false,
      cell: (f) => (
        <button
          type="button"
          onClick={(event) => {
            event.stopPropagation();
            setSharing(f);
          }}
          className="max-w-[104px] truncate rounded-sm text-left text-ink transition-colors duration-150 hover:text-brand focus-visible:shadow-focus"
          title={t("documents.list.shareTitle", { name: f.name })}
        >
          {shareLabel(f)}
        </button>
      ),
    },
    { id: "actions", header: "", align: "right", width: 40, cell: (f) => <span className="flex justify-end" onClick={(event) => event.stopPropagation()}>{menu(f)}</span> },
  ];

  const emptyState = (
    <EmptyState
      size="md"
      title={range ? t("documents.empty.noFoldersPeriodTitle") : t("documents.empty.noFoldersTitle")}
      description={range ? t("documents.empty.noFoldersPeriodDescription") : t("documents.empty.noFoldersDescription")}
      action={
        <Button leadingIcon={<Plus />} onClick={() => setCreating(true)}>
          {t("documents.list.newFolder")}
        </Button>
      }
    />
  );

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <PageHeader
          title={t("documents.list.title")}
          subtitle={t("documents.list.subtitle")}
          actions={
            <>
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
              <DateRangePicker aria-label={t("documents.list.dateRangeAria")} value={range} onChange={setRange} className="w-[300px]" />
              <Button leadingIcon={<Plus />} onClick={() => setCreating(true)}>
                {t("documents.list.newFolder")}
              </Button>
            </>
          }
        />

        {isError ? (
          <EmptyState
            title={t("documents.error.foldersTitle")}
            description={t("documents.error.foldersDescription")}
            action={
              <Button variant="secondary" onClick={() => refetch()}>
                {t("common.action.tryAgain")}
              </Button>
            }
          />
        ) : view === "grid" ? (
          !isLoading && folders.length === 0 ? (
            emptyState
          ) : (
            <FolderGrid folders={folders} loading={isLoading} onOpen={open} menu={menu} />
          )
        ) : (
          <DataTable
            columns={columns}
            data={folders}
            loading={isLoading}
            onRowClick={open}
            defaultPageSize={10}
            pageSizeOptions={[10, 20, 50]}
            minWidth={940}
            entityLabel={t("documents.list.entity")}
            empty={emptyState}
            aria-label={t("documents.list.tableAria")}
          />
        )}
      </Card>

      <FolderDrawer open={creating} onOpenChange={setCreating} />
      <FolderDrawer open={Boolean(renaming)} onOpenChange={(o) => !o && setRenaming(null)} folder={renaming} />
      <ShareModal folder={sharing} onClose={() => setSharing(null)} />
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(o) => !o && !remove.isPending && setDeleting(null)}
        title={t("documents.confirm.deleteFolderTitle")}
        description={deleting ? t("documents.confirm.deleteFolderDescription", { name: deleting.name, count: deleting.fileCount }) : undefined}
        confirmLabel={t("common.confirm.delete")}
        cancelLabel={t("common.confirm.cancel")}
        loading={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("documents.toast.folderDeleted"), { description: t("documents.toast.folderDeletedDescription", { name: deleting.name }) });
              setDeleting(null);
            },
            onError: (error) => toast.error(t("documents.toast.folderDeleteFailed"), { description: error.message }),
          })
        }
      />
    </Page>
  );
}
