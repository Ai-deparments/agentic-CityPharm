// /payroll/periods/archive/:periodId — a closed month, read-only: totals, everyone's lines, the Excel file, and a
// correction per person that goes into the next open month.
import { useState } from "react";
import { Navigate, useParams } from "react-router";
import { FileDown, PencilLine } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { useT } from "@/i18n";
import { HttpError } from "@/lib/http";
import { formatDateRange } from "@/lib/format";
import type { PeriodRecordRow } from "../data/types-v2";
import { archiveExportUrl } from "../api/payroll-v2-api";
import { useArchiveDetail } from "../api/queries-v2";
import { dateTimeLabel, monthLabel } from "../lib/v2";
import { PeriodStatusBadge } from "../components/v2/badges";
import { CorrectionDialog } from "../components/v2/correction-dialog";
import { CategoryBreakdown, RecordsTable, TotalsCards } from "../components/v2/period-records";

const BACK = "/payroll/periods?tab=archive";

export function ArchiveDetailPage() {
  const t = useT();
  const { periodId } = useParams();
  const id = Number(periodId);
  const valid = Number.isInteger(id) && id > 0;
  const detail = useArchiveDetail(valid ? id : 0);
  const [correcting, setCorrecting] = useState<PeriodRecordRow | null>(null);

  if (!valid) return <Navigate to={BACK} replace />;

  if (detail.isError) {
    const notFound = detail.error instanceof HttpError && detail.error.status === 404;
    return (
      <Page>
        <PageHeader title={t("payrollV2.archive.detailTitle")} backTo={BACK} />
        <Card>
          <EmptyState
            title={notFound ? t("payrollV2.archive.notFound") : t("payrollV2.state.loadError")}
            action={notFound ? undefined : <Button onClick={() => detail.refetch()}>{t("payrollV2.action.retry")}</Button>}
          />
        </Card>
      </Page>
    );
  }

  const data = detail.data;
  const period = data?.period;
  const closedAt = period?.paidAt ?? period?.frozenAt ?? null;

  return (
    <Page>
      <PageHeader
        backTo={BACK}
        title={period ? t("payrollV2.archive.detailTitleMonth", { month: monthLabel(period.periodStart) }) : <Skeleton className="h-6 w-56" />}
        subtitle={period ? `${formatDateRange(period.periodStart, period.periodEnd)} · ${t("payrollV2.money.inSom")}` : undefined}
        actions={
          period ? (
            <>
              <PeriodStatusBadge status={period.status} />
              <Button asChild variant="outline" size="md">
                <a href={archiveExportUrl(period.id)} download>
                  <FileDown aria-hidden />
                  {t("payrollV2.archive.exportExcel")}
                </a>
              </Button>
            </>
          ) : null
        }
      />

      <Alert tone="info" title={t("payrollV2.archive.closedTitle")}>
        {closedAt ? `${t("payrollV2.archive.closedAt", { date: dateTimeLabel(closedAt) })} ` : null}
        {t("payrollV2.archive.closedNote")}
      </Alert>

      <TotalsCards totals={data?.totals} loading={detail.isPending} />

      <Card className="flex flex-col gap-8">
        {data ? <CategoryBreakdown byCategory={data.totals.byCategory} /> : null}
        <RecordsTable
          records={data?.records ?? []}
          loading={detail.isPending}
          action={{
            header: t("payrollV2.archive.column.correction"),
            cell: (row) => (
              <Button
                size="sm"
                variant="outline"
                leadingIcon={<PencilLine />}
                onClick={() => setCorrecting(row)}
                aria-label={t("payrollV2.correction.openAria", { name: row.name })}
              >
                {t("payrollV2.correction.button")}
              </Button>
            ),
          }}
        />
      </Card>

      {period ? <CorrectionDialog open={correcting !== null} onOpenChange={(open) => !open && setCorrecting(null)} period={period} record={correcting} /> : null}
    </Page>
  );
}
