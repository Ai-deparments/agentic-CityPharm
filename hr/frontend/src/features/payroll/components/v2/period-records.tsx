// The parts a period summary and an archived month share: the totals, the per-category breakdown and the
// per-employee table whose rows open the payslip lines.
import { useMemo, useState, type ReactNode } from "react";
import { Banknote, CircleMinus, Users, Wallet } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import { SearchInput } from "@/components/ui/input";
import { StatCard } from "@/components/shared/stat-card";
import { EmptyState } from "@/components/shared/empty-state";
import { PersonCell } from "@/components/shared/person-cell";
import { tEnum, useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatInteger } from "@/lib/format";
import type { LineV2, PeriodRecordRow, PeriodTotals } from "../../data/types-v2";
import { localized, som, somSigned } from "../../lib/v2";
import { LineCategoryBadge } from "./badges";
import { ExpandableTable, type ExpandableColumn } from "./expandable-table";

export function TotalsCards({ totals, loading }: { totals: PeriodTotals | undefined; loading?: boolean }) {
  const t = useT();
  return (
    <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard variant="kpi" icon={<Users />} title={t("payrollV2.totals.employees")} value={totals ? formatInteger(totals.employees) : "—"} loading={loading} />
      <StatCard variant="kpi" icon={<Wallet />} title={t("payrollV2.totals.gross")} value={som(totals?.gross)} loading={loading} />
      <StatCard variant="kpi" icon={<CircleMinus />} title={t("payrollV2.totals.deductions")} value={totals ? som(Math.abs(totals.deductions)) : "—"} loading={loading} />
      <StatCard variant="kpi" icon={<Banknote />} title={t("payrollV2.totals.net")} value={som(totals?.net)} loading={loading} />
    </div>
  );
}

/** Sum per line category (salary, KPI, fines…), largest effect first. */
export function CategoryBreakdown({ byCategory }: { byCategory: Record<string, number> }) {
  const t = useT();
  const entries = Object.entries(byCategory)
    .filter(([, amount]) => amount !== 0)
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
  if (entries.length === 0) return null;
  return (
    <section aria-labelledby="payroll-v2-by-category" className="flex flex-col gap-3">
      <h2 id="payroll-v2-by-category" className="text-base font-semibold text-ink">
        {t("payrollV2.totals.byCategory")}
      </h2>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {entries.map(([category, amount]) => (
          <li key={category} className="flex items-center justify-between gap-3 rounded-control border border-line px-4 py-3">
            <span className="min-w-0 truncate text-sm font-medium text-ink-2">{tEnum("payrollV2.category", category)}</span>
            <span className={cn("shrink-0 text-sm font-semibold tabular-nums", amount < 0 ? "text-danger" : "text-ink")}>{somSigned(amount)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** One person's payslip lines: category, what it is and why, signed amount. */
export function LinesTable({ lines }: { lines: readonly LineV2[] }) {
  const t = useT();
  if (lines.length === 0) return <p className="text-xs font-medium text-ink-3">{t("payrollV2.lines.empty")}</p>;
  return (
    <table className="w-full border-separate border-spacing-0 text-left" aria-label={t("payrollV2.lines.aria")}>
      <thead>
        <tr>
          <th scope="col" className="w-36 pb-2 text-[11px] font-semibold text-ink-3">
            {t("payrollV2.lines.category")}
          </th>
          <th scope="col" className="pb-2 text-[11px] font-semibold text-ink-3">
            {t("payrollV2.lines.label")}
          </th>
          <th scope="col" className="w-36 pb-2 text-right text-[11px] font-semibold text-ink-3">
            {t("payrollV2.lines.amount")}
          </th>
        </tr>
      </thead>
      <tbody>
        {lines.map((line) => {
          const reason = localized(line.reason, line.reasonRu);
          return (
            <tr key={line.id}>
              <td className="border-t border-line py-2 pr-3 align-top">
                <LineCategoryBadge category={line.category} />
              </td>
              <td className="border-t border-line py-2 pr-3 align-top">
                <p className="text-xs font-semibold text-ink">{localized(line.label, line.labelRu)}</p>
                {reason ? <p className="mt-0.5 text-[11px] font-medium text-ink-3">{reason}</p> : null}
              </td>
              <td className={cn("border-t border-line py-2 text-right align-top text-xs font-semibold tabular-nums", line.amount < 0 ? "text-danger" : "text-ink")}>
                {somSigned(line.amount)}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export interface RecordsTableProps {
  records: readonly PeriodRecordRow[];
  loading?: boolean;
  /** Extra last column (e.g. the archive's "Correction" button). */
  action?: { header: ReactNode; cell: (row: PeriodRecordRow) => ReactNode };
  empty?: ReactNode;
}

/** Per-employee table: base, gross, deductions, net; a row opens its lines. Searchable by name, number, department. */
export function RecordsTable({ records, loading, action, empty }: RecordsTableProps) {
  const t = useT();
  const [query, setQuery] = useState("");
  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return records;
    return records.filter((row) => row.name.toLowerCase().includes(needle) || row.employeeNo.toLowerCase().includes(needle) || row.department.toLowerCase().includes(needle));
  }, [records, query]);

  const columns = useMemo<ExpandableColumn<PeriodRecordRow>[]>(() => {
    const list: ExpandableColumn<PeriodRecordRow>[] = [
      {
        id: "name",
        header: t("payrollV2.records.employee"),
        minWidth: 200,
        cell: (row) => <PersonCell name={row.name} secondary={[row.employeeNo, row.department].filter(Boolean).join(" · ")} avatar={<Avatar name={row.name} size="xs" />} />,
      },
      {
        id: "base",
        header: t("payrollV2.records.base"),
        align: "right",
        minWidth: 110,
        // a month split by days shows the paid base and how it was split (the salary of the last paid day in the hint)
        cell: (row) =>
          row.baseReason ? (
            <span title={localized(row.baseReason, row.baseReasonRu)} className="underline decoration-dotted underline-offset-4">
              {som(row.actual)}
            </span>
          ) : (
            som(row.base)
          ),
      },
      { id: "gross", header: t("payrollV2.records.gross"), align: "right", minWidth: 110, cell: (row) => som(row.gross) },
      {
        id: "deductions",
        header: t("payrollV2.records.deductions"),
        align: "right",
        minWidth: 110,
        cell: (row) => (row.totalDeductions ? <span className="text-danger">{som(Math.abs(row.totalDeductions))}</span> : som(0)),
      },
      {
        id: "net",
        header: t("payrollV2.records.net"),
        align: "right",
        minWidth: 120,
        cell: (row) => <span className={cn("font-semibold", row.net < 0 ? "text-danger" : "text-ink")}>{som(row.net)}</span>,
      },
    ];
    if (action) list.push({ id: "action", header: action.header, align: "right", minWidth: 120, cell: action.cell });
    return list;
  }, [t, action]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h2 className="text-base font-semibold text-ink">{t("payrollV2.records.title", { count: records.length })}</h2>
        <SearchInput size="sm" wrapperClassName="w-full sm:w-72" aria-label={t("payrollV2.records.searchAria")} placeholder={t("payrollV2.records.search")} value={query} onValueChange={setQuery} />
      </div>
      <ExpandableTable
        aria-label={t("payrollV2.records.aria")}
        columns={columns}
        rows={rows}
        rowKey={(row) => String(row.recordId)}
        loading={loading}
        minWidth={760}
        renderExpanded={(row) => <LinesTable lines={row.lines} />}
        expandLabel={(row) => t("payrollV2.records.showLines", { name: row.name })}
        empty={empty ?? <EmptyState size="sm" title={query ? t("payrollV2.records.noMatch") : t("payrollV2.records.empty")} />}
      />
    </div>
  );
}
