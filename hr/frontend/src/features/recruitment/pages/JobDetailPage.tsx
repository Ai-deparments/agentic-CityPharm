import { useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { Clock, LayoutGrid, List, Pencil, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Drawer } from "@/components/ui/drawer";
import { IconButton } from "@/components/ui/icon-button";
import { SearchInput } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Tooltip } from "@/components/ui/tooltip";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { useT } from "@/i18n";
import { useActivities, useCandidates, useJob, useStages } from "../api/hooks";
import { candidateName } from "../data/types";
import { ActivityFeed } from "../components/ActivityFeed";
import { AddCandidatesMenu } from "../components/AddCandidatesMenu";
import { CandidateKanban } from "../components/CandidateKanban";
import { CandidateTable } from "../components/CandidateTable";
import { JobFormDrawer } from "../components/JobFormDrawer";
import { useCandidateActions } from "../components/useCandidateActions";

type View = "list" | "board";

/** Recruitment → Jobs → job detail (frames 60, 61 + candidate overlays 63–65). */
export function JobDetailPage() {
  const t = useT();
  const { jobId = "" } = useParams();
  const navigate = useNavigate();
  const job = useJob(jobId);
  const [search, setSearch] = useState("");
  const [view, setView] = useState<View>("list");
  const [editOpen, setEditOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const candidates = useCandidates({ jobId, search });
  const actions = useCandidateActions(jobId);

  const stages = useMemo(() => {
    const ids = job.data?.stageIds ?? [];
    return actions.stages.filter((s) => ids.length === 0 || ids.includes(s.id));
  }, [actions.stages, job.data?.stageIds]);

  if (!job.isLoading && !job.data) {
    return (
      <Page>
        <Card>
          <EmptyState size="lg" title={t("recruitment.jobs.notFound")} description={t("recruitment.jobs.notFoundDescription")} action={<Button onClick={() => navigate("/recruitment/jobs")}>{t("recruitment.jobs.backToJobs")}</Button>} />
        </Card>
      </Page>
    );
  }

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <PageHeader
          title={t("recruitment.jobs.title")}
          breadcrumb={[{ label: t("recruitment.jobs.breadcrumb"), to: "/recruitment/jobs" }, { label: job.data?.title ?? "…" }]}
          actions={
            <>
              <SearchInput placeholder={t("recruitment.search.placeholder")} value={search} onValueChange={setSearch} wrapperClassName="w-[380px]" aria-label={t("recruitment.search.candidates")} />
              <AddCandidatesMenu onAddManually={actions.addManually} onBulkUpload={actions.bulkUpload} />
              <SegmentedControl
                variant="icon"
                aria-label={t("recruitment.view.label")}
                value={view}
                onValueChange={setView}
                options={[
                  { value: "list", icon: <List />, ariaLabel: t("recruitment.view.table") },
                  { value: "board", icon: <LayoutGrid />, ariaLabel: t("recruitment.view.board") },
                ]}
              />
              <Tooltip content={t("recruitment.detail.editJob")}>
                <IconButton variant="ghost" size="md" aria-label={t("recruitment.detail.editJob")} onClick={() => setEditOpen(true)}>
                  <Pencil />
                </IconButton>
              </Tooltip>
              <Tooltip content={t("recruitment.jobs.history")}>
                <IconButton variant="ghost" size="md" aria-label={t("recruitment.jobs.history")} onClick={() => setHistoryOpen(true)}>
                  <Clock />
                </IconButton>
              </Tooltip>
            </>
          }
        />

        {view === "list" ? (
          <CandidateTable
            candidates={candidates.data ?? []}
            stages={stages}
            loading={candidates.isLoading || actions.stagesLoading}
            onOpen={actions.open}
            onEdit={actions.edit}
            onDelete={actions.remove}
            onMove={actions.moveTo}
            emptyTitle={search ? t("recruitment.detail.noMatchTitle") : t("recruitment.detail.emptyTitle")}
            emptyDescription={search ? t("recruitment.detail.noMatchDescription") : t("recruitment.detail.emptyDescription")}
            emptyAction={
              search ? (
                <Button variant="secondary" size="md" onClick={() => setSearch("")}>
                  {t("recruitment.search.clear")}
                </Button>
              ) : (
                <Button size="md" leadingIcon={<Plus />} onClick={actions.addManually}>
                  {t("recruitment.detail.addCandidate")}
                </Button>
              )
            }
          />
        ) : (
          <CandidateKanban
            candidates={candidates.data ?? []}
            stages={stages}
            loading={candidates.isLoading || actions.stagesLoading}
            onMove={actions.moveTo}
            onOpen={actions.open}
            onEmail={actions.email}
            onDelete={actions.remove}
            onAdd={() => actions.addManually()}
          />
        )}
      </Card>

      {actions.overlays}
      <JobFormDrawer open={editOpen} onOpenChange={setEditOpen} job={job.data ?? null} />
      <JobHistoryDrawer jobId={jobId} open={historyOpen} onOpenChange={setHistoryOpen} />
    </Page>
  );
}

/** Clock icon → recent activity across the job's candidates (no reference frame; modest drawer). */
function JobHistoryDrawer({ jobId, open, onOpenChange }: { jobId: string; open: boolean; onOpenChange: (open: boolean) => void }) {
  const t = useT();
  const activities = useActivities({ jobId }, open);
  const candidates = useCandidates({ jobId }, open);
  const stages = useStages();
  const names = useMemo(() => new Map((candidates.data ?? []).map((c) => [c.id, candidateName(c)])), [candidates.data]);
  return (
    <Drawer open={open} onOpenChange={onOpenChange} size="md" title={t("recruitment.jobs.history")} description={t("recruitment.jobs.historyDescription")}>
      {activities.isLoading ? (
        <div className="flex flex-col gap-6" aria-busy>
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-4 w-full" />
          ))}
        </div>
      ) : (
        <ActivityFeed items={activities.data ?? []} stages={stages.data ?? []} candidateNames={names} />
      )}
    </Drawer>
  );
}
