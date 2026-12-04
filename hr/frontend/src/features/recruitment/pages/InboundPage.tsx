import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { formatDate } from "@/lib/format";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { SearchInput } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { EmptyState } from "@/components/shared/empty-state";
import { FilterBar, FilterItem } from "@/components/shared/filter-bar";
import { Page, PageHeader } from "@/components/shared/page";
import { PersonCell } from "@/components/shared/person-cell";
import { useT } from "@/i18n";
import type { CardRow, InboundStatus } from "../api/yollash-api";
import { useInbound, useJobOptions } from "../api/yollash-hooks";
import { AiRatingBadge, DecisionBadge, InterviewBadge, LoadError, RATING_ORDER, fullName, scoreText } from "../components/yollash-ui";

/** Recruitment → Bot arizalari: people who applied through the candidate Telegram bot, with the interview's score. */
export function InboundPage() {
  const t = useT();
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [jobId, setJobId] = useState("");
  const [status, setStatus] = useState<InboundStatus>("");
  const jobs = useJobOptions();
  const params = useMemo(() => ({ search, jobId: jobId ? Number(jobId) : undefined, status }), [search, jobId, status]);
  const inbound = useInbound(params);
  const filtered = Boolean(search || jobId || status);

  const clear = () => {
    setSearch("");
    setJobId("");
    setStatus("");
  };

  const columns = useMemo<DataTableColumn<CardRow>[]>(
    () => [
      {
        id: "name",
        header: t("yollash.col.name"),
        accessor: (row) => fullName(row),
        minWidth: 220,
        cell: (row) => <PersonCell name={fullName(row)} secondary={row.headline || row.key} avatar={<Avatar name={fullName(row)} size="xs" />} />,
      },
      { id: "job", header: t("yollash.col.job"), accessor: (row) => row.jobTitle ?? "", minWidth: 160, cell: (row) => row.jobTitle ?? "—" },
      {
        id: "score",
        header: t("yollash.col.score"),
        accessor: (row) => (row.score === null ? undefined : row.score / (row.scoreMax || 100)),
        minWidth: 90,
        cell: (row) => <span className="whitespace-nowrap font-semibold tabular-nums">{scoreText(row.score, row.scoreMax)}</span>,
      },
      {
        id: "aiRating",
        header: t("yollash.col.aiRating"),
        accessor: (row) => (row.aiRating ? RATING_ORDER[row.aiRating] : undefined),
        minWidth: 120,
        cell: (row) => <AiRatingBadge rating={row.aiRating} />,
      },
      { id: "interview", header: t("yollash.col.interview"), accessor: "interview", minWidth: 120, cell: (row) => <InterviewBadge state={row.interview} /> },
      { id: "decision", header: t("yollash.col.decision"), accessor: "decision", minWidth: 120, cell: (row) => <DecisionBadge decision={row.decision} /> },
      { id: "createdAt", header: t("yollash.col.date"), accessor: "createdAt", minWidth: 100, cell: (row) => formatDate(row.createdAt) },
    ],
    [t],
  );

  return (
    <Page>
      <PageHeader
        title={t("yollash.inbound.title")}
        subtitle={t("yollash.inbound.subtitle")}
        actions={<SearchInput placeholder={t("yollash.search")} value={search} onValueChange={setSearch} wrapperClassName="w-[380px] max-w-full" aria-label={t("yollash.search")} />}
      />
      <Card className="flex flex-col gap-6">
        <FilterBar>
          <FilterItem width={260}>
            <Select
              aria-label={t("yollash.col.job")}
              value={jobId}
              onValueChange={setJobId}
              options={[{ value: "", label: t("yollash.inbound.allJobs") }, ...(jobs.data ?? []).map((job) => ({ value: String(job.id), label: job.title }))]}
            />
          </FilterItem>
          <FilterItem width={220}>
            <Select
              aria-label={t("common.label.status")}
              value={status}
              onValueChange={(value) => setStatus(value as InboundStatus)}
              options={[
                { value: "", label: t("common.label.allStatus") },
                { value: "pending", label: t("yollash.inbound.status.pending") },
                { value: "hired", label: t("yollash.inbound.status.hired") },
                { value: "rejected", label: t("yollash.inbound.status.rejected") },
              ]}
            />
          </FilterItem>
        </FilterBar>
        {inbound.isError ? <LoadError error={inbound.error} onRetry={() => void inbound.refetch()} /> : null}
        <DataTable
          columns={columns}
          data={inbound.data ?? []}
          loading={inbound.isLoading}
          defaultSort={{ id: "createdAt", desc: true }}
          onRowClick={(row) => navigate(`/recruitment/card/${row.id}`)}
          minWidth={960}
          aria-label={t("yollash.inbound.aria")}
          empty={
            <EmptyState
              size="sm"
              title={filtered ? t("yollash.noMatchTitle") : t("yollash.inbound.emptyTitle")}
              description={filtered ? t("yollash.noMatchDescription") : t("yollash.inbound.emptyDescription")}
              action={
                filtered ? (
                  <Button variant="secondary" size="md" onClick={clear}>
                    {t("common.action.clearFilters")}
                  </Button>
                ) : undefined
              }
            />
          }
        />
      </Card>
    </Page>
  );
}
