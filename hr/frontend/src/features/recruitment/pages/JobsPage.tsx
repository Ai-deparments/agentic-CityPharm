import { useState } from "react";
import { useNavigate } from "react-router";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { tEnum, useT } from "@/i18n";
import { Button } from "@/components/ui/button";
import { SearchInput } from "@/components/ui/input";
import { ConfirmDialog, SuccessDialog } from "@/components/shared/dialogs";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { useDeleteJob, useJobs, useUpdateJobStatus } from "../api/hooks";
import type { JobWithStats } from "../api/recruitment-api";
import type { Job } from "../data/types";
import { JobCard, JobCardSkeleton } from "../components/JobCard";
import { JobFormDrawer } from "../components/JobFormDrawer";
import { YollashCard } from "@/features/grafik/cards";

/** Recruitment → Jobs (frames 58, 59, 66–69). */
export function JobsPage() {
  const t = useT();
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const jobs = useJobs({ search });
  const updateStatus = useUpdateJobStatus();
  const removeJob = useDeleteJob();
  const [drawer, setDrawer] = useState<{ open: boolean; job: Job | null }>({ open: false, job: null });
  const [created, setCreated] = useState<Job | null>(null);
  const [deleting, setDeleting] = useState<JobWithStats | null>(null);

  const rows = jobs.data ?? [];

  return (
    <Page>
      <PageHeader
        title={t("recruitment.jobs.title")}
        subtitle={t("recruitment.jobs.subtitle")}
        actions={
          <>
            <SearchInput placeholder={t("recruitment.search.placeholder")} value={search} onValueChange={setSearch} wrapperClassName="w-[380px]" aria-label={t("recruitment.search.jobs")} />
            <Button leadingIcon={<Plus />} onClick={() => setDrawer({ open: true, job: null })}>
              {t("common.action.addNew")}
            </Button>
          </>
        }
      />

      <YollashCard href="" />

      {jobs.isLoading ? (
        <div className="flex flex-col gap-6" aria-busy>
          {Array.from({ length: 4 }, (_, i) => (
            <JobCardSkeleton key={i} />
          ))}
        </div>
      ) : jobs.isError ? (
        <EmptyState
          framed
          title={t("recruitment.jobs.loadError")}
          description={t("common.state.errorHint")}
          action={<Button variant="secondary" onClick={() => jobs.refetch()}>{t("common.action.tryAgain")}</Button>}
        />
      ) : rows.length === 0 ? (
        <EmptyState
          size="lg"
          framed
          title={search ? t("recruitment.jobs.noMatchTitle") : t("recruitment.jobs.emptyTitle")}
          description={search ? t("recruitment.jobs.noMatchDescription") : t("recruitment.jobs.emptyDescription")}
          action={
            search ? (
              <Button variant="secondary" onClick={() => setSearch("")}>
                {t("recruitment.search.clear")}
              </Button>
            ) : (
              <Button leadingIcon={<Plus />} onClick={() => setDrawer({ open: true, job: null })}>
                {t("common.action.addNew")}
              </Button>
            )
          }
        />
      ) : (
        <div className="flex flex-col gap-6">
          {rows.map((job) => (
            <JobCard
              key={job.id}
              job={job}
              statusPending={updateStatus.isPending && updateStatus.variables?.id === job.id}
              onStatusChange={(status) =>
                updateStatus.mutate(
                  { id: job.id, status },
                  {
                    onSuccess: () => toast.success(t("recruitment.jobs.statusChanged", { title: job.title, status: tEnum("recruitment.jobStatus", status) })),
                    onError: () => toast.error(t("recruitment.jobs.statusError")),
                  },
                )
              }
              onView={() => navigate(job.id)}
              onEdit={() => setDrawer({ open: true, job })}
              onDelete={() => setDeleting(job)}
            />
          ))}
        </div>
      )}

      <JobFormDrawer open={drawer.open} job={drawer.job} onOpenChange={(open) => setDrawer((d) => ({ ...d, open }))} onCreated={setCreated} />

      <SuccessDialog
        open={Boolean(created)}
        onOpenChange={(open) => !open && setCreated(null)}
        title={t("recruitment.jobs.successTitle")}
        description={t("recruitment.jobs.successDescription")}
        actionLabel={t("recruitment.jobs.checkNow")}
        onAction={() => {
          const id = created?.id;
          setCreated(null);
          if (id) navigate(id);
        }}
      />

      {deleting && deleting.candidateCount > 0 ? (
        // A vacancy with people in it is never deleted (they would go with it, hired ones too): it is closed instead.
        <ConfirmDialog
          open
          tone="primary"
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("recruitment.jobs.keepTitle")}
          description={
            deleting.status === "CLOSED"
              ? t("recruitment.jobs.keepClosed", { title: deleting.title, count: deleting.candidateCount })
              : t("recruitment.jobs.keepDescription", { title: deleting.title, count: deleting.candidateCount })
          }
          confirmLabel={deleting.status === "CLOSED" ? t("recruitment.jobs.keepOk") : t("recruitment.jobs.keepClose")}
          loading={updateStatus.isPending}
          onConfirm={() => {
            const job = deleting;
            if (job.status === "CLOSED") return setDeleting(null);
            updateStatus.mutate(
              { id: job.id, status: "CLOSED" },
              {
                onSuccess: () => {
                  setDeleting(null);
                  toast.success(t("recruitment.jobs.statusChanged", { title: job.title, status: tEnum("recruitment.jobStatus", "CLOSED") }));
                },
                onError: () => toast.error(t("recruitment.jobs.statusError")),
              },
            );
          }}
        />
      ) : (
        <ConfirmDialog
          open={Boolean(deleting)}
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("recruitment.jobs.deleteTitle")}
          description={t("recruitment.jobs.deleteEmpty", { title: deleting?.title ?? "" })}
          loading={removeJob.isPending}
          onConfirm={() =>
            deleting &&
            removeJob.mutate(deleting.id, {
              onSuccess: () => {
                setDeleting(null);
                toast.success(t("recruitment.jobs.deleted"));
              },
              onError: () => toast.error(t("recruitment.jobs.deleteError")),
            })
          }
        />
      )}
    </Page>
  );
}
