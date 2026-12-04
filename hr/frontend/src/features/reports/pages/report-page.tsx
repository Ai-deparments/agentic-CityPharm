import { useMemo, useState, type ReactNode } from "react";
import { Navigate, useParams, useSearchParams } from "react-router";
import { FileDown } from "lucide-react";
import { Button, Card, CardHeader } from "@/components/ui";
import { EmptyState, Page, PageHeader, SectionNav, SplitLayout } from "@/components/shared";
import { useT } from "@/i18n";
import { useExportReport, useReport } from "../api/hooks";
import { ReportChart, ReportChartSkeleton } from "../components/report-chart";
import { ReportFiltersBar } from "../components/report-filters";
import { ReportSummary } from "../components/report-summary";
import { REPORT_DEFINITIONS, employeeDataFilters, type ReportDefinition } from "../components/definitions";
import { EMPTY_FILTERS, isEmployeeDataTab, isReportKey, type ReportFilters } from "../data/types";

/** `/reports/:reportKey` — every report page (frames 98–106). Unknown keys go back to the index. */
export function ReportPage() {
  const { reportKey } = useParams();
  if (!isReportKey(reportKey)) return <Navigate to="/reports" replace />;
  return <ReportView key={reportKey} definition={REPORT_DEFINITIONS[reportKey]} />;
}

function ReportView({ definition }: { definition: ReportDefinition }) {
  const t = useT();
  const [params, setParams] = useSearchParams();
  const tabs = definition.tabs;
  const tabParam = params.get("tab");
  const tab = tabs ? (isEmployeeDataTab(tabParam) && tabs.some((item) => item.value === tabParam) ? tabParam : tabs[0]!.value) : "default";
  const kinds = tabs ? employeeDataFilters(tab) : definition.filters;

  const initialFilters = useMemo<ReportFilters>(
    () => ({ ...EMPTY_FILTERS, range: definition.defaultRange ?? null }),
    [definition.defaultRange],
  );
  const [filters, setFilters] = useState<ReportFilters>(initialFilters);
  // Only the filters this tab shows take part in the query, so hidden values never filter silently.
  const effective = useMemo<ReportFilters>(
    () => ({
      range: kinds.includes("range") ? filters.range : null,
      status: kinds.includes("status") ? filters.status : "",
      type: kinds.includes("type") ? filters.type : "",
      department: kinds.includes("department") ? filters.department : "",
      job: kinds.includes("job") ? filters.job : "",
      office: kinds.includes("office") ? filters.office : "",
      gender: kinds.includes("gender") ? filters.gender : "",
      reason: kinds.includes("reason") ? filters.reason : "",
    }),
    [filters, kinds],
  );

  const report = useReport(definition, effective, tab);
  const exporter = useExportReport();
  const loading = report.isPending;
  const payload = report.data;
  const isEmpty = !loading && !report.isError && (payload?.count ?? 0) === 0;
  const activeTab = tabs?.find((item) => item.value === tab);
  const cardTitle = activeTab?.cardTitle ?? definition.cardTitle ?? definition.title;
  const fileName = `${definition.key}${tabs ? `-${tab}` : ""}.csv`;

  const download = (
    <Button
      leadingIcon={<FileDown />}
      loading={exporter.isPending}
      disabled={loading || !payload}
      onClick={() => payload && exporter.mutate({ fileName, table: payload.csv })}
    >
      {t("reports.page.download")}
    </Button>
  );
  const breadcrumb = [{ label: t("reports.page.breadcrumb"), to: "/reports" }, { label: definition.crumb }];
  const resetFilters = () => setFilters(initialFilters);

  const tableEmpty: ReactNode = (
    <EmptyState
      size="sm"
      title={t("reports.page.emptyTitle")}
      description={t("reports.page.emptyDescription")}
      action={
        <Button variant="outline" size="sm" onClick={resetFilters}>
          {t("common.action.clearFilters")}
        </Button>
      }
    />
  );

  const body = (
    <>
      <ReportFiltersBar kinds={kinds} value={filters} onChange={setFilters} />
      {report.isError ? (
        <EmptyState
          title={t("reports.page.errorTitle")}
          description={t("reports.page.errorDescription")}
          action={<Button onClick={() => void report.refetch()}>{t("common.action.tryAgain")}</Button>}
        />
      ) : (
        <>
          {loading ? (
            <ReportChartSkeleton kind={chartKindOf(definition, tab)} />
          ) : payload?.chart && !isEmpty ? (
            <ReportChart spec={payload.chart} />
          ) : null}
          <ReportSummary items={isEmpty ? undefined : payload?.summary} loading={loading} />
          {definition.renderTable(payload, loading, tab, tableEmpty)}
        </>
      )}
    </>
  );

  if (definition.headerPlacement === "card") {
    return (
      <Page>
        <Card className="flex flex-col gap-6">
          <PageHeader title={definition.title} breadcrumb={breadcrumb} actions={download} />
          {body}
        </Card>
      </Page>
    );
  }

  const card = (
    <Card className="flex flex-col gap-6">
      <CardHeader title={cardTitle} actions={download} />
      {body}
    </Card>
  );

  return (
    <Page>
      <PageHeader title={definition.title} breadcrumb={breadcrumb} />
      {tabs ? (
        <SplitLayout
          asideWidth={300}
          aside={
            <SectionNav
              aria-label={t("reports.page.subReports")}
              value={tab}
              onValueChange={(next) => setParams(next === tabs[0]!.value ? {} : { tab: next }, { replace: true })}
              items={tabs.map((item) => ({ value: item.value, label: item.label, icon: item.icon }))}
            />
          }
        >
          {card}
        </SplitLayout>
      ) : (
        card
      )}
    </Page>
  );
}

/** Lets the skeleton match the chart shape before the first payload arrives. */
function chartKindOf(definition: ReportDefinition, tab: string): "donut" | "bar" | undefined {
  if (definition.key === "employee-data") return tab === "birthday" ? undefined : "donut";
  if (definition.key === "headcount") return "donut";
  if (definition.key === "onboarding" || definition.key === "offboarding" || definition.key === "turnover" || definition.key === "recruitment-pipeline") return "bar";
  return undefined;
}
