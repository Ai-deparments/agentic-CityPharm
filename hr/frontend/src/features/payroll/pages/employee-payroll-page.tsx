// Frame 53 — Payroll list: title + date range with attached Download button, selectable table, pagination.
import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { FileDown } from "lucide-react";
import { toast } from "sonner";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DateRangePicker } from "@/components/ui/date-picker";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { PersonCell } from "@/components/shared/person-cell";
import { useT } from "@/i18n";
import { formatInteger } from "@/lib/format";
import { currentMonthRange } from "@/lib/company-date";
import type { DateRange, PayrollRow } from "../data/types";
import { downloadTextFile, payrollRowsToCsv } from "../api/export";
import { requestPayrollExport } from "../api/payroll-api";
import { usePayrollList } from "../api/queries";

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

export function readRange(params: URLSearchParams): DateRange {
  const from = params.get("from");
  const to = params.get("to");
  return from && to && ISO_DATE.test(from) && ISO_DATE.test(to) && from <= to ? { from, to } : currentMonthRange();
}

export function rangeSearch(range: DateRange) {
  return `?from=${range.from}&to=${range.to}`;
}

/** Ten-column table: amounts are whole so'm without the unit (the subtitle states "summalar so'mda") so the card keeps its width. */
const money = (value: number) => formatInteger(value);

export function EmployeePayrollPage() {
  const t = useT();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const range = useMemo(() => readRange(params), [params]);
  const [selected, setSelected] = useState<string[]>([]);
  const [exporting, setExporting] = useState(false);

  const list = usePayrollList({ ...range });
  const rows = list.data ?? [];

  const setRange = (next: DateRange | null) => {
    const value = next ?? currentMonthRange();
    setParams({ from: value.from, to: value.to }, { replace: true });
  };

  const openDetail = (row: PayrollRow) => navigate(`${row.employeeId}${rangeSearch(range)}`);

  const download = async () => {
    const chosen = selected.length > 0 ? rows.filter((row) => selected.includes(row.id)) : rows;
    if (chosen.length === 0) {
      toast.error(t("payroll.list.toast.nothing"));
      return;
    }
    setExporting(true);
    try {
      const data = await requestPayrollExport(chosen);
      const ok = downloadTextFile(`payroll_${range.from}_${range.to}.csv`, payrollRowsToCsv(data));
      if (ok) toast.success(t("payroll.list.toast.downloaded", { count: data.length }));
      else toast.error(t("payroll.list.toast.downloadFailed"));
    } catch (error) {
      console.error(error);
      toast.error(t("payroll.list.toast.prepareFailed"));
    } finally {
      setExporting(false);
    }
  };

  const columns = useMemo<DataTableColumn<PayrollRow>[]>(
    () => [
      {
        id: "name",
        header: t("payroll.column.employee"),
        accessor: "name",
        minWidth: 176,
        cell: (row) => <PersonCell name={row.name} secondary={row.email} avatar={<Avatar name={row.name} tint={row.avatarTint} size="xs" />} />,
      },
      { id: "employeeNo", header: t("payroll.column.employeeNo"), accessor: "employeeNo", minWidth: 90 },
      { id: "totalComp", header: t("payroll.column.totalCompShort"), accessor: "totalComp", cell: (row) => money(row.totalComp), minWidth: 96 },
      { id: "salary", header: t("payroll.column.salary"), accessor: "salary", cell: (row) => money(row.salary), minWidth: 92 },
      { id: "actual", header: t("payroll.column.actual"), accessor: "actual", cell: (row) => money(row.actual), minWidth: 92 },
      { id: "recurring", header: t("payroll.column.recurring"), accessor: "recurring", cell: (row) => money(row.recurring), minWidth: 92 },
      { id: "oneOff", header: t("payroll.column.oneOff"), accessor: "oneOff", cell: (row) => money(row.oneOff), minWidth: 88 },
      { id: "offset", header: t("payroll.column.offset"), accessor: "offset", cell: (row) => money(row.offset), minWidth: 84 },
      { id: "overtime", header: t("payroll.column.overtime"), accessor: "overtime", cell: (row) => money(row.overtime), minWidth: 72 },
    ],
    [t],
  );

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <PageHeader
          title={t("payroll.list.title")}
          subtitle={t("payroll.list.subtitle")}
          actions={
            <div className="flex items-stretch">
              <DateRangePicker
                aria-label={t("payroll.list.periodAria")}
                size="lg"
                title={t("payroll.list.setPeriod")}
                value={range}
                onChange={setRange}
                align="end"
                className="w-[328px] rounded-r-none"
              />
              <Button leadingIcon={<FileDown />} className="rounded-l-none" loading={exporting} onClick={download}>
                {t("common.action.download")}
              </Button>
            </div>
          }
        />
        <DataTable
          aria-label={t("payroll.list.tableAria")}
          columns={columns}
          data={rows}
          loading={list.isPending}
          selectable
          selectedIds={selected}
          onSelectedIdsChange={setSelected}
          onRowClick={openDetail}
          defaultPageSize={10}
          pageSizeOptions={[10, 20, 50]}
          minWidth={960}
          entityLabel={t("payroll.list.entity")}
          empty={<EmptyState size="sm" title={t("payroll.list.emptyTitle")} description={t("payroll.list.emptyDescription")} />}
        />
      </Card>
    </Page>
  );
}
