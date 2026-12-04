import { useMemo } from "react";
import { FileDown, Pencil, Trash2 } from "lucide-react";
import { formatDate } from "@/lib/format";
import { Avatar } from "@/components/ui/avatar";
import { IconButton } from "@/components/ui/icon-button";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { EmptyState } from "@/components/shared/empty-state";
import { PersonCell } from "@/components/shared/person-cell";
import { useT } from "@/i18n";
import { candidateName, type Candidate, type Job, type Stage } from "../data/types";
import { StageDropdown } from "./StageDropdown";
import { saveCandidateFile } from "./candidate-files";

export interface CandidateTableProps {
  candidates: readonly Candidate[];
  stages: readonly Stage[];
  /** Pass the job map to show the "Job" column (Candidates page, frame 70). Omit on the job detail (frame 60). */
  jobs?: readonly Job[];
  loading?: boolean;
  onOpen: (candidate: Candidate) => void;
  onEdit: (candidate: Candidate) => void;
  onDelete: (candidate: Candidate) => void;
  onMove: (candidate: Candidate, stageId: string) => void;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyAction?: React.ReactNode;
}

/** Candidates table shared by the job detail (frame 60) and the Candidates page (frame 70). */
export function CandidateTable({ candidates, stages, jobs, loading = false, onOpen, onEdit, onDelete, onMove, emptyTitle, emptyDescription, emptyAction }: CandidateTableProps) {
  const t = useT();
  const jobById = useMemo(() => new Map((jobs ?? []).map((j) => [j.id, j])), [jobs]);
  const stageById = useMemo(() => new Map(stages.map((s) => [s.id, s])), [stages]);

  const columns = useMemo<DataTableColumn<Candidate>[]>(() => {
    const cols: DataTableColumn<Candidate>[] = [
      {
        id: "name",
        header: t("recruitment.table.name"),
        accessor: (c) => candidateName(c),
        minWidth: 200,
        cell: (c) => <PersonCell name={candidateName(c)} secondary={c.email} avatar={<Avatar name={candidateName(c)} tint={c.avatarTint} size="sm" />} />,
      },
      { id: "phone", header: t("common.label.phone"), accessor: "phone", minWidth: 130 },
    ];
    if (jobs) cols.push({ id: "job", header: t("recruitment.table.job"), accessor: (c) => jobById.get(c.jobId)?.department ?? "-", minWidth: 120 });
    cols.push(
      {
        id: "cv",
        header: t("recruitment.table.cv"),
        accessor: (c) => c.cvName ?? "",
        minWidth: 120,
        cell: (c) =>
          c.cvName ? (
            <span className="flex items-center justify-between gap-2 pr-1">
              <span className="max-w-[140px] truncate" title={c.cvName}>{c.cvName}</span>
              <button
                type="button"
                disabled={!c.cvKept}
                title={c.cvKept ? undefined : t("recruitment.files.notKept")}
                onClick={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                  if (c.cvName) void saveCandidateFile(c.id, "cv", c.cvName);
                }}
                aria-label={t("recruitment.table.download", { name: c.cvName })}
                className="grid size-6 shrink-0 place-items-center rounded-sm text-ink-3 transition-colors duration-150 hover:bg-subtle hover:text-ink disabled:pointer-events-none disabled:opacity-40"
              >
                <FileDown className="size-4" strokeWidth={1.75} aria-hidden />
              </button>
            </span>
          ) : (
            "-"
          ),
      },
      { id: "createdAt", header: t("common.label.createdDate"), accessor: "createdAt", minWidth: 120, cell: (c) => formatDate(c.createdAt) },
      {
        id: "stage",
        header: t("recruitment.table.stage"),
        accessor: (c) => stageById.get(c.stageId)?.order ?? 99,
        minWidth: 150,
        cell: (c) => <StageDropdown stages={stages} value={c.stageId} onChange={(stageId) => onMove(c, stageId)} candidateName={candidateName(c)} />,
      },
      {
        id: "actions",
        header: t("common.label.action"),
        align: "right",
        width: 104,
        // pinned to the right edge: when the columns are wider than the card (1440 with long e-mails, any phone) the
        // table scrolls, and edit / delete stay in sight (audit 27.11: the column was cut off at 1440). -right-1: the
        // scroll box has px-1, and its padding would show the next column behind the pinned one
        headerClassName: "sticky -right-1 z-[1]",
        className: "sticky -right-1 z-[1] bg-surface transition-colors duration-150 group-hover/row:bg-[color-mix(in_srgb,var(--color-subtle)_60%,var(--color-surface))]",
        cell: (c) => (
          <span className="flex justify-end gap-2" onClick={(event) => event.stopPropagation()}>
            <IconButton tone="edit" aria-label={t("recruitment.table.edit", { name: candidateName(c) })} onClick={() => onEdit(c)}>
              <Pencil />
            </IconButton>
            <IconButton tone="delete" aria-label={t("recruitment.table.delete", { name: candidateName(c) })} onClick={() => onDelete(c)}>
              <Trash2 />
            </IconButton>
          </span>
        ),
      },
    );
    return cols;
  }, [t, jobs, jobById, stageById, stages, onEdit, onDelete, onMove]);

  return (
    <DataTable
      columns={columns}
      data={candidates}
      loading={loading}
      onRowClick={onOpen}
      minWidth={jobs ? 1000 : 900}
      entityLabel={t("recruitment.table.entity")}
      aria-label={t("recruitment.table.aria")}
      empty={<EmptyState size="sm" title={emptyTitle ?? t("recruitment.table.emptyTitle")} description={emptyDescription ?? t("recruitment.table.emptyDescription")} action={emptyAction} />}
    />
  );
}
