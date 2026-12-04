// /payroll/periods/:periodId — one month's summary: what to check first (warnings), totals, sums per category and
// every person's payslip lines. The status buttons are the same as on the list.
import { Link, Navigate, useNavigate, useParams } from "react-router";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { hasMessage, t as translate, useT, type MessageKey } from "@/i18n";
import { HttpError } from "@/lib/http";
import { formatDateRange } from "@/lib/format";
import type { PeriodWarning } from "../data/types-v2";
import { usePeriodSummary } from "../api/queries-v2";
import { dateTimeLabel, monthLabel, staleReasonsText } from "../lib/v2";
import { PeriodStatusBadge } from "../components/v2/badges";
import { PeriodActions } from "../components/v2/period-actions";
import { CategoryBreakdown, RecordsTable, TotalsCards } from "../components/v2/period-records";

const warningText = (warning: PeriodWarning) => {
  const key = `payrollV2.warning.${warning.code}`;
  return hasMessage(key) ? translate(key as MessageKey, { count: warning.count }) : translate("payrollV2.warning.other", { code: warning.code, count: warning.count });
};

export function PeriodSummaryPage() {
  const t = useT();
  const { periodId } = useParams();
  const navigate = useNavigate();
  const id = Number(periodId);
  const valid = Number.isInteger(id) && id > 0;
  const summary = usePeriodSummary(valid ? id : 0);

  if (!valid) return <Navigate to={periodId === "archive" ? "/payroll/periods?tab=archive" : "/payroll/periods"} replace />;

  if (summary.isError) {
    const notFound = summary.error instanceof HttpError && summary.error.status === 404;
    return (
      <Page>
        <PageHeader title={t("payrollV2.summary.title")} backTo="/payroll/periods" />
        <Card>
          <EmptyState
            title={notFound ? t("payrollV2.summary.notFound") : t("payrollV2.state.loadError")}
            action={notFound ? undefined : <Button onClick={() => summary.refetch()}>{t("payrollV2.action.retry")}</Button>}
          />
        </Card>
      </Page>
    );
  }

  const data = summary.data;
  const period = data?.period;

  return (
    <Page>
      <PageHeader
        backTo="/payroll/periods"
        title={period ? t("payrollV2.summary.titleMonth", { month: monthLabel(period.periodStart) }) : <Skeleton className="h-6 w-56" />}
        subtitle={period ? `${formatDateRange(period.periodStart, period.periodEnd)} · ${t("payrollV2.money.inSom")}` : undefined}
        actions={
          period ? (
            <>
              <PeriodStatusBadge status={period.status} stale={period.stale} />
              <PeriodActions period={period} size="md" onDeleted={() => navigate("/payroll/periods", { replace: true })} />
            </>
          ) : null
        }
      />

      {period?.closed ? (
        <Alert tone="info" action={<Link to={`/payroll/periods/archive/${period.id}`} className="text-sm font-semibold underline underline-offset-4">{t("payrollV2.summary.openArchive")}</Link>}>
          {t("payrollV2.summary.closedNote")}
        </Alert>
      ) : null}
      {period && period.status === "DRAFT" && (data?.records.length ?? 0) === 0 ? <Alert tone="info">{t("payrollV2.summary.notCalculated")}</Alert> : null}
      {period?.stale ? (
        <Alert tone="warn" title={t("payrollV2.summary.staleTitle", { at: dateTimeLabel(period.staleSince) })}>
          {t("payrollV2.summary.staleNote", { reasons: staleReasonsText(period.staleReasons) })}
        </Alert>
      ) : null}
      {data?.warnings.filter((warning) => warning.count > 0).map((warning) => (
        <Alert key={warning.code} tone="warn">
          {warningText(warning)}
        </Alert>
      ))}

      <TotalsCards totals={data?.totals} loading={summary.isPending} />

      <Card className="flex flex-col gap-8">
        {data ? <CategoryBreakdown byCategory={data.totals.byCategory} /> : null}
        <RecordsTable records={data?.records ?? []} loading={summary.isPending} />
      </Card>
    </Page>
  );
}
