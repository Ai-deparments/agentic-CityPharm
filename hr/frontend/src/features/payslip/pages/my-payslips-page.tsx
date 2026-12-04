// /payslip — "Ish haqi varaqalari". NO REFERENCE FRAME: built from the product's own patterns
// (stat tiles of frames 32/45, card page with table of frame 53, right drawer for detail).
import { useMemo, useState } from "react";
import { Eye, FileDown } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { IconButton } from "@/components/ui/icon-button";
import { Select } from "@/components/ui/select";
import { DataTable, type DataTableColumn } from "@/components/shared/data-table";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader } from "@/components/shared/page";
import { StatCard } from "@/components/shared/stat-card";
import { tEnum, useT } from "@/i18n";
import { formatDate, formatDateRange, formatMoney } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Payslip } from "../data/types";
import { useMyPayslips, usePayslipYears } from "../api/queries";
import { PayslipDrawer, STATUS_TONE, downloadPayslip, periodTitle } from "../components/payslip-drawer";

const DEFAULT_YEAR = "2023";

export function MyPayslipsPage() {
  const t = useT();
  const user = useSession((state) => state.user);
  const years = usePayslipYears();
  const [year, setYear] = useState(DEFAULT_YEAR);
  const [viewing, setViewing] = useState<Payslip | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);

  const list = useMyPayslips({ year });
  const rows = list.data ?? [];
  const paid = rows.filter((slip) => slip.status === "PAID");
  const latest = paid[0];
  const yearToDate = paid.reduce((total, slip) => total + slip.netPay, 0);

  const download = async (slip: Payslip) => {
    setDownloadingId(slip.id);
    await downloadPayslip(slip);
    setDownloadingId(null);
  };

  const columns = useMemo<DataTableColumn<Payslip>[]>(
    () => [
      {
        id: "period",
        header: t("payslip.column.period"),
        accessor: "periodStart",
        minWidth: 220,
        cell: (slip) => (
          <div className="min-w-0">
            <p className="text-[13px] font-semibold leading-[18px] text-ink">{periodTitle(slip)}</p>
            <p className="text-[11px] font-medium leading-4 text-ink-3">{formatDateRange(slip.periodStart, slip.periodEnd)}</p>
          </div>
        ),
      },
      { id: "payDate", header: t("payslip.column.payDate"), accessor: "payDate", cell: (slip) => formatDate(slip.payDate), minWidth: 120 },
      { id: "gross", header: t("payslip.column.gross"), accessor: "grossPay", cell: (slip) => formatMoney(slip.grossPay), minWidth: 110 },
      { id: "deductions", header: t("payslip.column.deductions"), accessor: "totalDeductions", cell: (slip) => formatMoney(slip.totalDeductions), minWidth: 110 },
      { id: "net", header: t("payslip.column.net"), accessor: "netPay", cell: (slip) => <span className="font-semibold">{formatMoney(slip.netPay)}</span>, minWidth: 110 },
      {
        id: "status",
        header: t("common.label.status"),
        accessor: "status",
        minWidth: 120,
        cell: (slip) => (
          <Badge tone={STATUS_TONE[slip.status]} fixed>
            {tEnum("payslip.status", slip.status)}
          </Badge>
        ),
      },
      {
        id: "actions",
        header: t("common.label.action"),
        align: "right",
        width: 104,
        cell: (slip) => (
          <span className="flex justify-end gap-2" onClick={(event) => event.stopPropagation()}>
            <IconButton tone="view" aria-label={t("payslip.list.viewAria", { period: periodTitle(slip) })} onClick={() => setViewing(slip)}>
              <Eye />
            </IconButton>
            <IconButton
              tone="edit"
              aria-label={t("payslip.list.downloadAria", { period: periodTitle(slip) })}
              disabled={slip.status !== "PAID" || downloadingId === slip.id}
              onClick={() => download(slip)}
            >
              <FileDown />
            </IconButton>
          </span>
        ),
      },
    ],
    [downloadingId, t],
  );

  const yearOptions = (years.data ?? [DEFAULT_YEAR]).map((value) => ({ value, label: value }));

  return (
    <Page>
      <PageHeader
        title={t("payslip.list.title")}
        subtitle={t("payslip.list.subtitle", { name: user?.name ?? t("payslip.list.yourAccount") })}
        actions={<Select aria-label={t("payslip.list.yearAria")} options={yearOptions} value={year} onValueChange={setYear} className="w-[160px]" />}
      />
      <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
        <StatCard
          title={t("payslip.stats.latestNet")}
          value={latest ? formatMoney(latest.netPay) : "-"}
          info={latest ? t("payslip.stats.paidOn", { date: formatDate(latest.payDate) }) : undefined}
          loading={list.isPending}
        />
        <StatCard title={t("payslip.stats.yearNet", { year })} value={formatMoney(yearToDate)} info={t("payslip.stats.yearNetInfo")} loading={list.isPending} />
        <StatCard
          title={t("payslip.stats.count")}
          value={String(rows.length)}
          info={t("payslip.stats.countInfo", { paid: paid.length, processing: rows.length - paid.length })}
          loading={list.isPending}
        />
      </div>
      <Card className="flex flex-col gap-6">
        <CardHeader title={t("payslip.list.cardTitle")} description={t("payslip.list.cardDescription")} />
        <DataTable
          aria-label={t("payslip.list.tableAria")}
          columns={columns}
          data={rows}
          loading={list.isPending}
          onRowClick={setViewing}
          defaultPageSize={12}
          pageSizeOptions={[6, 12, 24]}
          minWidth={900}
          entityLabel={t("payslip.list.entity")}
          defaultSort={{ id: "period", desc: true }}
          empty={<EmptyState size="sm" title={t("payslip.list.emptyTitle")} description={t("payslip.list.emptyDescription", { year })} />}
        />
      </Card>
      <PayslipDrawer slip={viewing} onOpenChange={(open) => !open && setViewing(null)} />
    </Page>
  );
}
