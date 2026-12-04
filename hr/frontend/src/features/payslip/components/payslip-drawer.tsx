// Detail drawer for one payslip: summary grid, earnings, deductions, net pay band, download action.
import { useState } from "react";
import { FileDown } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { KeyValueGrid } from "@/components/shared/key-value-grid";
import { t, tEnum, useT } from "@/i18n";
import { formatDate, formatDateRange, formatMoney, formatMonthYear } from "@/lib/format";
import type { Payslip, PayslipLine } from "../data/types";
import { requestPayslipFile } from "../api/payslip-api";

/** "Yanvar 2023" */
export const periodTitle = (slip: Payslip) => formatMonthYear(slip.periodStart);
export const STATUS_TONE = { PAID: "success", PROCESSING: "warn" } as const;

const formatMinutes = (minutes: number) =>
  minutes === 0 ? "-" : t("payslip.time.hoursMinutes", { hours: Math.floor(minutes / 60), minutes: String(minutes % 60).padStart(2, "0") });

function LineList({ title, lines, total, totalLabel }: { title: string; lines: readonly PayslipLine[]; total: number; totalLabel: string }) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-base font-semibold text-ink">{title}</h3>
      <ul className="divide-y divide-line rounded-card border border-line">
        {lines.map((line) => (
          <li key={line.label} className="flex items-center justify-between gap-4 px-5 py-3.5 text-sm">
            <span className="font-medium text-ink-2">{line.label}</span>
            <span className="font-semibold text-ink">{formatMoney(line.amount)}</span>
          </li>
        ))}
        <li className="flex items-center justify-between gap-4 bg-app px-5 py-3.5 text-sm last:rounded-b-card">
          <span className="font-semibold text-ink">{totalLabel}</span>
          <span className="font-bold text-ink">{formatMoney(total)}</span>
        </li>
      </ul>
    </section>
  );
}

export async function downloadPayslip(slip: Payslip) {
  try {
    const content = await requestPayslipFile(slip);
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `payslip_${slip.periodStart.slice(0, 7)}.txt`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast.success(t("payslip.drawer.toast.downloaded", { period: periodTitle(slip) }));
  } catch (error) {
    console.error("Payslip download failed", error);
    toast.error(t("payslip.drawer.toast.downloadFailed"));
  }
}

interface PayslipDrawerProps {
  slip: Payslip | null;
  onOpenChange: (open: boolean) => void;
}

export function PayslipDrawer({ slip, onOpenChange }: PayslipDrawerProps) {
  const t = useT();
  const [downloading, setDownloading] = useState(false);
  const open = slip !== null;

  const download = async () => {
    if (!slip) return;
    setDownloading(true);
    await downloadPayslip(slip);
    setDownloading(false);
  };

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      size="md"
      title={slip ? t("payslip.drawer.title", { period: periodTitle(slip) }) : t("payslip.drawer.titleEmpty")}
      description={slip ? formatDateRange(slip.periodStart, slip.periodEnd) : undefined}
      headerExtra={slip ? <Badge tone={STATUS_TONE[slip.status]}>{tEnum("payslip.status", slip.status)}</Badge> : undefined}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            {t("common.action.close")}
          </Button>
          <Button leadingIcon={<FileDown />} loading={downloading} onClick={download}>
            {t("common.action.download")}
          </Button>
        </>
      }
    >
      {slip ? (
        <div className="flex flex-col gap-7">
          <KeyValueGrid
            columns={3}
            layout="stack"
            items={[
              { label: t("payslip.drawer.payDate"), value: formatDate(slip.payDate) },
              { label: t("payslip.drawer.workedDays"), value: t("payslip.drawer.workedDaysValue", { days: slip.workedDays }) },
              { label: t("payslip.drawer.overtime"), value: formatMinutes(slip.overtimeMinutes) },
              { label: t("payslip.drawer.paidTo"), value: `${slip.bank.bankName} · ${slip.bank.accountNumber}`, full: true },
            ]}
          />
          <LineList title={t("payslip.drawer.earnings")} lines={slip.earnings} total={slip.grossPay} totalLabel={t("payslip.drawer.grossPay")} />
          <LineList title={t("payslip.drawer.deductions")} lines={slip.deductions} total={slip.totalDeductions} totalLabel={t("payslip.drawer.totalDeductions")} />
          <div className="flex items-center justify-between gap-4 rounded-card bg-brand-soft px-6 py-5">
            <span className="text-base font-semibold text-ink">{t("payslip.drawer.netPay")}</span>
            <span className="text-2xl font-bold text-brand">{formatMoney(slip.netPay)}</span>
          </div>
        </div>
      ) : null}
    </Drawer>
  );
}
