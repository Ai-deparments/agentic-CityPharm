import { useMemo, useState } from "react";
import { LayoutGrid, List, Plus } from "lucide-react";

import { namesOf, useDirectory } from "@/lib/directory";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DateRangePicker, type DateRangeValue } from "@/components/ui/date-picker";
import { SearchInput } from "@/components/ui/input";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Select, toOptions } from "@/components/ui/select";
import { FilterBar, FilterItem } from "@/components/shared/filter-bar";
import { Page, PageHeader } from "@/components/shared/page";
import { useT } from "@/i18n";
import { useCandidates, useJobs } from "../api/hooks";
import { AddCandidatesMenu } from "../components/AddCandidatesMenu";
import { CandidateKanban } from "../components/CandidateKanban";
import { CandidateTable } from "../components/CandidateTable";
import { useCandidateActions } from "../components/useCandidateActions";

// No date filter by default: a fixed past range hid every new candidate (audit 26.11).
const DEFAULT_RANGE: DateRangeValue | null = null;

/** Recruitment → Candidates (frame 70 + overlays 71, 72). */
export function CandidatesPage() {
  const directory = useDirectory();
  const OFFICES = namesOf(directory.offices);
  const t = useT();
  const [search, setSearch] = useState("");
  const [range, setRange] = useState<DateRangeValue | null>(DEFAULT_RANGE);
  const [jobId, setJobId] = useState("");
  const [office, setOffice] = useState("");
  const [stageId, setStageId] = useState("");
  const [view, setView] = useState<"list" | "board">("list");
  const jobs = useJobs();
  const actions = useCandidateActions();
  const params = useMemo(
    () => ({ search, jobId: jobId || undefined, office: office || undefined, stageId: stageId || undefined, from: range?.from, to: range?.to }),
    [search, jobId, office, stageId, range],
  );
  const candidates = useCandidates(params);
  const filtered = Boolean(search || jobId || office || stageId || range);

  const clear = () => {
    setSearch("");
    setJobId("");
    setOffice("");
    setStageId("");
    setRange(null);
  };

  return (
    <Page>
      <PageHeader
        title={t("recruitment.candidates.title")}
        subtitle={t("recruitment.candidates.subtitle")}
        actions={
          <>
            <SearchInput placeholder={t("recruitment.search.placeholder")} value={search} onValueChange={setSearch} wrapperClassName="w-[380px]" aria-label={t("recruitment.search.candidates")} />
            <AddCandidatesMenu
              onAddManually={() => {
                setRange(null);
                actions.addManually();
              }}
              onBulkUpload={() => {
                setRange(null);
                actions.bulkUpload();
              }}
            />
          </>
        }
      />
      <Card className="flex flex-col gap-6">
        <FilterBar>
          <FilterItem grow minWidth={320}>
            <DateRangePicker value={range} onChange={setRange} aria-label={t("recruitment.candidates.dateRange")} />
          </FilterItem>
          <FilterItem width={200}>
            <Select
              aria-label={t("recruitment.candidates.job")}
              value={jobId}
              onValueChange={setJobId}
              options={[{ value: "", label: t("recruitment.candidates.allJobs") }, ...(jobs.data ?? []).map((j) => ({ value: j.id, label: j.title, description: `${j.department} · ${j.office}` }))]}
            />
          </FilterItem>
          <FilterItem width={200}>
            <Select aria-label={t("recruitment.candidates.location")} value={office} onValueChange={setOffice} options={toOptions(OFFICES, t("recruitment.candidates.allLocations"))} />
          </FilterItem>
          <FilterItem width={200}>
            <Select aria-label={t("common.label.status")} value={stageId} onValueChange={setStageId} options={[{ value: "", label: t("common.label.allStatus") }, ...actions.stages.map((s) => ({ value: s.id, label: s.name }))]} />
          </FilterItem>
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
        </FilterBar>
        {view === "board" ? (
          <CandidateKanban
            candidates={candidates.data ?? []}
            stages={actions.stages}
            loading={candidates.isLoading || actions.stagesLoading}
            onMove={actions.moveTo}
            onOpen={actions.open}
            onEmail={actions.email}
            onDelete={actions.remove}
            onAdd={() => actions.addManually()}
            columnMaxHeight={720}
          />
        ) : (
        <CandidateTable
          candidates={candidates.data ?? []}
          stages={actions.stages}
          jobs={jobs.data ?? []}
          loading={candidates.isLoading || actions.stagesLoading || jobs.isLoading}
          onOpen={actions.open}
          onEdit={actions.edit}
          onDelete={actions.remove}
          onMove={actions.moveTo}
          emptyTitle={filtered ? t("recruitment.candidates.noMatchTitle") : t("recruitment.table.emptyTitle")}
          emptyDescription={filtered ? t("recruitment.candidates.noMatchDescription") : t("recruitment.table.emptyDescription")}
          emptyAction={
            filtered ? (
              <Button variant="secondary" size="md" onClick={clear}>
                {t("common.action.clearFilters")}
              </Button>
            ) : (
              <Button size="md" leadingIcon={<Plus />} onClick={actions.addManually}>
                {t("recruitment.detail.addCandidate")}
              </Button>
            )
          }
        />
        )}
      </Card>
      {actions.overlays}
    </Page>
  );
}
