import type { ComponentType, ReactNode } from "react";
import { getYear, parseISO } from "date-fns";
import { Avatar, Badge } from "@/components/ui";
import { DataTable, PersonCell, type DataTableColumn } from "@/components/shared";
import type { EmployeeStatus } from "@/data/people";
import { t, tEnum } from "@/i18n";
import { formatDate, formatMonthShort, formatPercent } from "@/lib/format";
import type { ChartSpec, DateRange, FilterKind, PersonRow, ReportFilters, ReportKey, SummaryItem } from "../../data/types";

export interface ReportTab {
  value: string;
  label: string;
  icon: ReactNode;
  /** Heading of the report card for this tab ("Tug'ilgan kunlar"). */
  cardTitle: string;
}

/** Data loaded for one report + tab + filter combination. `rows` is opaque here; `renderTable` knows its real type. */
export interface ReportPayload {
  rows: readonly unknown[];
  count: number;
  chart: ChartSpec | null;
  summary: readonly SummaryItem[];
  csv: readonly (readonly string[])[];
}

export interface ReportDefinition {
  key: ReportKey;
  /** H1 ("Kadrlar qo'nimsizligi"). */
  title: string;
  /** Last breadcrumb item ("Xodimlar ma'lumotlari"). */
  crumb: string;
  /** page = title on the gray background + H2 inside the card (frames 98–101) · card = title + breadcrumb inside the card (frames 102–106). */
  headerPlacement: "page" | "card";
  /** H2 inside the card when `headerPlacement === "page"` and the report has no tabs. */
  cardTitle?: string;
  filters: readonly FilterKind[];
  defaultRange?: DateRange;
  tabs?: readonly ReportTab[];
  load: (filters: ReportFilters, tab: string) => Promise<ReportPayload>;
  renderTable: (payload: ReportPayload | undefined, loading: boolean, tab: string, empty: ReactNode) => ReactNode;
}

interface ReportSpec<T> {
  key: ReportKey;
  title: string;
  crumb: string;
  headerPlacement: "page" | "card";
  cardTitle?: string;
  filters: readonly FilterKind[];
  defaultRange?: DateRange;
  tabs?: readonly ReportTab[];
  fetch: (filters: ReportFilters, tab: string) => Promise<readonly T[]>;
  columns: (tab: string) => readonly DataTableColumn<T>[];
  chart?: (rows: readonly T[], filters: ReportFilters, tab: string) => ChartSpec | null;
  summary: (rows: readonly T[], tab: string) => readonly SummaryItem[];
  /** Horizontal scroll threshold of the table (px). */
  minWidth?: number;
  entityLabel?: string;
}

const cellText = (value: unknown): string => {
  if (value === null || value === undefined) return "";
  if (value instanceof Date) return formatDate(value.toISOString().slice(0, 10));
  return String(value);
};

/** Captures the row type once so pages can stay generic. The single cast is the type boundary of the opaque payload. */
export function defineReport<T>(spec: ReportSpec<T>): ReportDefinition {
  const toCsv = (rows: readonly T[], tab: string): string[][] => {
    const columns = spec.columns(tab).filter((column) => column.accessor !== undefined);
    const header = columns.map((column) => (typeof column.header === "string" ? column.header : column.id));
    const body = rows.map((row) =>
      columns.map((column) => {
        const accessor = column.accessor;
        if (accessor === undefined) return "";
        return cellText(typeof accessor === "function" ? accessor(row) : row[accessor]);
      }),
    );
    return [header, ...body];
  };

  return {
    key: spec.key,
    title: spec.title,
    crumb: spec.crumb,
    headerPlacement: spec.headerPlacement,
    cardTitle: spec.cardTitle,
    filters: spec.filters,
    defaultRange: spec.defaultRange,
    tabs: spec.tabs,
    async load(filters, tab) {
      const rows = await spec.fetch(filters, tab);
      return {
        rows,
        count: rows.length,
        chart: spec.chart ? spec.chart(rows, filters, tab) : null,
        summary: spec.summary(rows, tab),
        csv: toCsv(rows, tab),
      };
    },
    renderTable(payload, loading, tab, empty) {
      const rows = (payload?.rows ?? []) as readonly T[];
      return (
        <DataTable<T>
          columns={spec.columns(tab)}
          data={rows}
          loading={loading}
          empty={empty}
          minWidth={spec.minWidth}
          entityLabel={spec.entityLabel ?? t("reports.entity.entries")}
          aria-label={t("reports.page.tableAria", { title: spec.title })}
        />
      );
    },
  };
}

// ---------------------------------------------------------------------------------------------------------------------
// Shared columns and helpers

const STATUS_TONE: Record<EmployeeStatus, "success" | "warn" | "violet" | "danger"> = {
  ACTIVE: "success",
  ON_BOARDING: "warn",
  PROBATION: "violet",
  ON_LEAVE: "danger",
};

export function StatusBadge({ status }: { status: EmployeeStatus }) {
  return (
    <Badge tone={STATUS_TONE[status]} fixed>
      {tEnum("common.employeeStatus", status)}
    </Badge>
  );
}

export const personColumns = <T extends PersonRow>(): { name: DataTableColumn<T>; employeeNo: DataTableColumn<T> } => ({
  name: {
    id: "name",
    header: t("reports.column.employee"),
    accessor: (row) => row.name,
    minWidth: 180,
    cell: (row) => <PersonCell name={row.name} secondary={row.email} avatar={<Avatar name={row.name} tint={row.avatarTint} size="xs" />} />,
  },
  employeeNo: { id: "employeeNo", header: t("reports.column.employeeNo"), accessor: (row) => row.employeeNo, width: 100 },
});

export const col = <T,>(id: string, header: string, accessor: (row: T) => string | number | null, extra: Partial<DataTableColumn<T>> = {}): DataTableColumn<T> => ({
  id,
  header,
  accessor,
  ...extra,
});

export const dateCol = <T,>(id: string, header: string, pick: (row: T) => string, extra: Partial<DataTableColumn<T>> = {}): DataTableColumn<T> => ({
  id,
  header,
  accessor: (row) => pick(row),
  cell: (row) => formatDate(pick(row)),
  ...extra,
});

export const statusCol = <T extends PersonRow>(header = t("common.label.status")): DataTableColumn<T> => ({
  id: "status",
  header,
  accessor: (row) => tEnum("common.employeeStatus", row.status),
  sortable: false,
  width: 112,
  cell: (row) => <StatusBadge status={row.status} />,
});

/** "Yan" … "Dek" of the calendar year that contains the start of the range (frames 101, 103, 104). */
export function monthBuckets<T>(rows: readonly T[], range: DateRange | null, pick: (row: T) => string): { label: string; value: number }[] {
  const year = range ? getYear(parseISO(range.from)) : getYear(new Date());
  const counts = new Array<number>(12).fill(0);
  rows.forEach((row) => {
    const date = parseISO(pick(row));
    if (getYear(date) === year) counts[date.getMonth()] = (counts[date.getMonth()] ?? 0) + 1;
  });
  return counts.map((value, index) => ({ label: formatMonthShort(new Date(year, index, 1)), value }));
}

export const share = (part: number, total: number) => (total > 0 ? Math.round((part / total) * 100) : 0);

export const percentLabel = (value: number) => formatPercent(value);

/** "5 ta xodim" */
export const employeeCount = (count: number) => t("reports.summary.employeeCount", { count });

export type IconComponent = ComponentType<{ className?: string; strokeWidth?: number | string }>;
