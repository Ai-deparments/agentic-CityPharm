// /payroll/periods — "Davrlar va arxiv" (owner 20.11): just the months of the payroll sheet, grouped by year, newest
// first. A row opens that month's table; everything else (edit requests, finance's answer, the journal, who closed it)
// lives inside the month. The old PayrollPeriod pages keep their routes but are no longer shown here.
import { useMemo } from "react";
import { useNavigate } from "react-router";
import { Badge } from "@/components/ui";
import { Card } from "@/components/ui/card";
import { DataTable, type DataTableColumn, EmptyState, Page, PageHeader } from "@/components/shared";
import { useLocaleStore, useT } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { IshhaqiCard } from "@/features/grafik/cards";
import { type SheetMonthRow, useSheetMonths } from "../api/sheet-api";

type Tone = "neutral" | "orange" | "warn" | "teal" | "info";

export function monthState(m: SheetMonthRow): { key: string; tone: Tone } {
  if (m.status === "OPEN") return { key: "payrollSheet.arch.state.open", tone: "teal" };
  if (m.pending) return { key: "payrollSheet.arch.state.asked", tone: "warn" };
  if (m.editing) return { key: "payrollSheet.arch.state.editing", tone: "info" };
  if (m.edited) return { key: "payrollSheet.status.edited", tone: "orange" };
  return { key: "payrollSheet.arch.state.closed", tone: "neutral" };
}

export function PeriodsPage() {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const navigate = useNavigate();
  const months = useSheetMonths(true);
  const years = useMemo(() => {
    const by = new Map<string, SheetMonthRow[]>();
    for (const m of months.data?.items ?? []) {
      const y = m.month.slice(0, 4);
      by.set(y, [...(by.get(y) ?? []), m]);
    }
    return [...by.entries()].sort((a, b) => b[0].localeCompare(a[0]));
  }, [months.data]);

  const columns = useMemo<DataTableColumn<SheetMonthRow>[]>(
    () => [
      {
        id: "month",
        header: t("payrollSheet.arch.col.month"),
        className: "max-sm:px-2",
        headerClassName: "max-sm:px-2",
        cell: (m) => <span className="text-[13px] font-semibold text-ink">{(locale === "ru" ? m.label.ru : m.label.uz).replace(/\s+\d{4}$/, "")}</span>,
      },
      {
        id: "qolga",
        header: t("payrollSheet.arch.col.qolga"),
        align: "right",
        className: "max-sm:px-2",
        headerClassName: "max-sm:px-2",
        cell: (m) => (
          <span className="whitespace-nowrap tabular-nums text-[13px] font-semibold text-ink">
            {formatInteger(m.qolga)} <span className="text-xs font-medium text-ink-3">{t("common.money.currency")}</span>
          </span>
        ),
      },
      { id: "count", header: t("payrollSheet.arch.col.people"), align: "right", className: "max-sm:hidden", headerClassName: "max-sm:hidden", cell: (m) => <span className="tabular-nums">{m.count}</span> },
      {
        id: "status",
        header: t("payrollSheet.arch.col.status"),
        align: "right",
        className: "max-sm:px-2",
        headerClassName: "max-sm:px-2",
        cell: (m) => {
          const s = monthState(m);
          return (
            <Badge tone={s.tone} caps={false} size="sm">
              {t(s.key as "payrollSheet.arch.state.closed")}
            </Badge>
          );
        },
      },
    ],
    [locale, t],
  );

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <PageHeader title={t("payrollV2.periods.title")} subtitle={t("payrollSheet.arch.pageDesc")} />
        {months.isPending ? (
          <DataTable columns={columns} data={[]} loading footer="none" skeletonRows={3} />
        ) : years.length === 0 ? (
          <EmptyState size="sm" title={t("payrollSheet.arch.noMonths")} description={t("payrollSheet.arch.noMonthsHint")} />
        ) : (
          years.map(([year, items]) => (
            <section key={year} className="flex flex-col gap-3">
              <h2 className="text-base font-bold text-ink">{year}</h2>
              <DataTable
                aria-label={`${t("payrollV2.periods.title")} ${year}`}
                columns={columns}
                data={items}
                getRowId={(m) => m.month}
                footer="none"
                density="sm"
                onRowClick={(m) => navigate(`/payroll/employee?month=${m.month}`)}
              />
            </section>
          ))
        )}
      </Card>
      <IshhaqiCard compact />
    </Page>
  );
}
