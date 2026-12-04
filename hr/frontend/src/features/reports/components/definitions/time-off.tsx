import { t, tEnum } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { listTimeOffBalances, listTimeOffSchedule } from "../../api/reports-api";
import type { TimeOffBalanceRow, TimeOffScheduleRow } from "../../data/types";
import { col, dateCol, defineReport, personColumns, statusCol } from "./define-report";

const balance = personColumns<TimeOffBalanceRow>();
const schedule = personColumns<TimeOffScheduleRow>();

const sum = <T,>(rows: readonly T[], pick: (row: T) => number) => rows.reduce((total, row) => total + pick(row), 0);

export const timeOffBalanceReport = defineReport<TimeOffBalanceRow>({
  key: "time-off-balance",
  title: t("reports.timeOffBalance.title"),
  crumb: t("reports.timeOffBalance.title"),
  headerPlacement: "card",
  filters: ["office", "job", "status", "department"],
  fetch: listTimeOffBalances,
  columns: () => [
    balance.name,
    balance.employeeNo,
    col("department", t("common.label.department"), (row) => row.department),
    col("jobTitle", t("common.label.jobTitle"), (row) => row.jobTitle),
    col("office", t("common.label.office"), (row) => row.office),
    col("entitlement", t("reports.column.entitlement"), (row) => row.entitlement, { width: 112 }),
    col("carryOver", t("reports.column.carryOver"), (row) => row.carryOver, { width: 116 }),
    col("request", t("reports.column.request"), (row) => row.request, { width: 104 }),
    col("balance", t("reports.column.balance"), (row) => row.balance, { width: 88 }),
  ],
  summary: (rows) => [
    { label: t("reports.summary.employees"), value: formatInteger(rows.length) },
    { label: t("reports.summary.daysEntitled"), value: formatInteger(sum(rows, (row) => row.entitlement)) },
    { label: t("reports.summary.daysRequested"), value: formatInteger(sum(rows, (row) => row.request)) },
    { label: t("reports.summary.daysRemaining"), value: formatInteger(sum(rows, (row) => row.balance)) },
  ],
  minWidth: 960,
  entityLabel: t("reports.entity.entries"),
});

export const timeOffScheduleReport = defineReport<TimeOffScheduleRow>({
  key: "time-off-schedule",
  title: t("reports.timeOffSchedule.title"),
  crumb: t("reports.timeOffSchedule.title"),
  headerPlacement: "card",
  filters: ["office", "job", "status", "department"],
  fetch: listTimeOffSchedule,
  columns: () => [
    schedule.name,
    schedule.employeeNo,
    col("jobTitle", t("common.label.jobTitle"), (row) => row.jobTitle),
    dateCol("from", t("common.label.from"), (row) => row.from, { width: 130 }),
    dateCol("to", t("common.label.to"), (row) => row.to, { width: 130 }),
    col("type", t("common.label.type"), (row) => tEnum("reports.timeOffType", row.type), { minWidth: 200 }),
    statusCol(t("reports.column.employeeStatus")),
  ],
  summary: (rows) => [
    { label: t("reports.summary.requests"), value: formatInteger(rows.length) },
    { label: t("reports.summary.employees"), value: formatInteger(new Set(rows.map((row) => row.employeeId)).size) },
    { label: t("reports.summary.unpaid"), value: formatInteger(rows.filter((row) => row.type.includes("Unpaid")).length) },
  ],
  minWidth: 1000,
  entityLabel: t("reports.entity.entries"),
});
