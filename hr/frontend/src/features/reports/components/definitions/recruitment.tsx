import { t } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { listPipeline } from "../../api/reports-api";
import type { PipelineRow } from "../../data/types";
import { col, dateCol, defineReport, percentLabel, share } from "./define-report";

const total = (rows: readonly PipelineRow[], pick: (row: PipelineRow) => number) => rows.reduce((sum, row) => sum + pick(row), 0);

/** No reference frame exists for this report (named on the index only). Built from the same card + filters + bar chart + table pattern. */
export const recruitmentPipelineReport = defineReport<PipelineRow>({
  key: "recruitment-pipeline",
  title: t("reports.pipeline.title"),
  crumb: t("reports.pipeline.title"),
  headerPlacement: "card",
  filters: ["range", "department", "job", "office"],
  defaultRange: { from: "2023-01-01", to: "2023-12-31" },
  fetch: listPipeline,
  columns: () => [
    col("jobTitle", t("common.label.jobTitle"), (row) => row.jobTitle, { minWidth: 170, cell: (row) => <span className="font-semibold text-ink">{row.jobTitle}</span> }),
    col("department", t("common.label.department"), (row) => row.department),
    col("office", t("common.label.office"), (row) => row.office),
    dateCol("openedAt", t("reports.column.openedAt"), (row) => row.openedAt, { width: 130 }),
    col("applied", t("reports.column.applied"), (row) => row.applied, { width: 90 }),
    col("screening", t("reports.column.screening"), (row) => row.screening, { width: 100 }),
    col("interview", t("reports.column.interview"), (row) => row.interview, { width: 100 }),
    col("offer", t("reports.column.offer"), (row) => row.offer, { width: 80 }),
    col("hired", t("reports.column.hired"), (row) => row.hired, { width: 124 }),
  ],
  chart: (rows) => ({
    kind: "bar",
    unit: "count",
    data: [
      { label: t("reports.column.applied"), value: total(rows, (row) => row.applied) },
      { label: t("reports.column.screening"), value: total(rows, (row) => row.screening) },
      { label: t("reports.column.interview"), value: total(rows, (row) => row.interview) },
      { label: t("reports.column.offer"), value: total(rows, (row) => row.offer) },
      { label: t("reports.column.hired"), value: total(rows, (row) => row.hired) },
    ],
  }),
  summary: (rows) => {
    const applied = total(rows, (row) => row.applied);
    const hired = total(rows, (row) => row.hired);
    return [
      { label: t("reports.summary.openPositions"), value: formatInteger(rows.length) },
      { label: t("reports.summary.applicants"), value: formatInteger(applied) },
      { label: t("reports.summary.hired"), value: formatInteger(hired) },
      { label: t("reports.summary.conversion"), value: percentLabel(share(hired, applied)) },
    ];
  },
  minWidth: 1000,
  entityLabel: t("reports.entity.jobs"),
});
