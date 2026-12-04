import { Link } from "react-router";
import { MoreVertical, Pencil, Trash2, Users } from "lucide-react";
import { AvatarStack } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { IconButton } from "@/components/ui/icon-button";
import { Skeleton } from "@/components/ui/misc";
import { tEnum, useT } from "@/i18n";
import { candidateName, type JobStatus } from "../data/types";
import { JOB_STATUS_TONE, timeAgo } from "../data/helpers";
import type { JobWithStats } from "../api/recruitment-api";
import { JobStatusSelect } from "./JobStatusSelect";

export interface JobCardProps {
  job: JobWithStats;
  onStatusChange: (status: JobStatus) => void;
  onView: () => void;
  onEdit: () => void;
  onDelete: () => void;
  statusPending?: boolean;
}

/** Full-width job card of the Jobs list (frame 58): title + status badge, department · office, applicants, status select, kebab, created time. */
export function JobCard({ job, onStatusChange, onView, onEdit, onDelete, statusPending = false }: JobCardProps) {
  const t = useT();
  return (
    <Card padding="none" className="px-6 pb-6 pt-[22px]" data-testid="job-card">
      <div className="flex items-start justify-between gap-6">
        <div className="min-w-0">
          <div className="flex items-center gap-4">
            <Link to={job.id} className="truncate rounded-sm text-xl font-semibold text-ink outline-none transition-colors duration-150 hover:text-brand focus-visible:text-brand">
              {job.title}
            </Link>
            <Badge tone={JOB_STATUS_TONE[job.status]}>{tEnum("recruitment.jobStatus", job.status)}</Badge>
          </div>
          <p className="mt-[26px] text-sm font-medium text-ink-2">
            {job.department} <span className="mx-0.5">.</span> {job.office}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-3">
          <JobStatusSelect value={job.status} onChange={onStatusChange} disabled={statusPending} jobTitle={job.title} />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <IconButton variant="ghost" size="md" aria-label={t("recruitment.actionsFor", { name: job.title })}>
                <MoreVertical />
              </IconButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent>
              <DropdownMenuItem icon={<Users />} onSelect={onView}>
                {t("recruitment.jobs.viewCandidates")}
              </DropdownMenuItem>
              <DropdownMenuItem icon={<Pencil />} onSelect={onEdit}>
                {t("recruitment.jobs.edit")}
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem icon={<Trash2 />} tone="danger" onSelect={onDelete}>
                {t("recruitment.jobs.delete")}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
      <div className="mt-[18px] flex items-center justify-between gap-6">
        <div className="flex items-center gap-3 text-sm font-medium text-ink-2">
          {job.preview.length > 0 ? (
            <AvatarStack people={job.preview.map((c) => ({ name: candidateName(c), tint: c.avatarTint }))} max={3} size="sm" />
          ) : null}
          <span>{t("recruitment.jobs.candidatesApplied", { count: job.candidateCount })}</span>
        </div>
        <span className="text-sm font-medium text-ink-2">{t("recruitment.jobs.created", { time: timeAgo(job.createdAt) })}</span>
      </div>
    </Card>
  );
}

export function JobCardSkeleton() {
  return (
    <Card padding="none" className="px-6 pb-6 pt-[22px]" aria-hidden>
      <div className="flex items-start justify-between gap-6">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-4">
            <Skeleton className="h-5 w-40" />
            <Skeleton className="h-5 w-16" />
          </div>
          <Skeleton className="mt-7 h-3.5 w-44" />
        </div>
        <div className="flex items-center gap-3">
          <Skeleton shape="block" className="h-12 w-[124px] rounded-control" />
          <Skeleton shape="circle" className="size-6" />
        </div>
      </div>
      <div className="mt-5 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="flex -space-x-2">
            <Skeleton shape="circle" className="size-8" />
            <Skeleton shape="circle" className="size-8" />
            <Skeleton shape="circle" className="size-8" />
          </div>
          <Skeleton className="h-3.5 w-36" />
        </div>
        <Skeleton className="h-3.5 w-28" />
      </div>
    </Card>
  );
}
