// Frames 54–55 — Detail Payroll: pinned title, employee header, key/value grid, compensation rows and expandable sections.
// 18.11: the salary in force today and "change salary" (from a day, default the 1st of next month) for hr.payroll.edit.
import { useMemo, useState } from "react";
import { Wallet } from "lucide-react";
import { useParams, useSearchParams } from "react-router";
import { Accordion } from "@/components/ui/accordion";
import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { EmptyState } from "@/components/shared/empty-state";
import { KeyValueGrid } from "@/components/shared/key-value-grid";
import { Page } from "@/components/shared/page";
import { t, tEnum, useT } from "@/i18n";
import { useSession } from "@/lib/session";
import { formatDate, formatDateRange, formatMoney } from "@/lib/format";
import { useEmployeePayroll } from "../api/queries";
import { NotFoundError } from "../api/payroll-api";
import type { EmployeePayrollDetail } from "../data/types";
import { formatMinutes } from "../lib/time";
import { SectionRow, StaticRow, SummaryRow } from "../components/amount-rows";
import { MiniTable, type MiniTableColumn } from "../components/mini-table";
import { StickyTitle } from "../components/sticky-title";
import { SalaryChangeDialog } from "../components/v2/salary-change-dialog";
import { somUnit } from "../lib/v2";
import { rangeSearch, readRange } from "./employee-payroll-page";

type PeriodItem = EmployeePayrollDetail["recurringItems"][number];
type OvertimeItem = EmployeePayrollDetail["overtimeEntries"][number];
type AttendanceItem = EmployeePayrollDetail["attendance"][number];
type DependentItem = EmployeePayrollDetail["profile"]["dependents"][number];

const zeroHours = () => t("payroll.time.zero");

const ITEM_COLUMNS: MiniTableColumn<PeriodItem>[] = [
  { id: "label", header: t("payroll.table.component"), cell: (item) => item.label, width: "40%" },
  { id: "period", header: t("payroll.table.period"), cell: (item) => item.period },
  { id: "amount", header: t("common.label.amount"), cell: (item) => formatMoney(item.amount), align: "right" },
];

const OVERTIME_COLUMNS: MiniTableColumn<OvertimeItem>[] = [
  { id: "period", header: t("payroll.table.period"), cell: (item) => item.period, width: "40%" },
  { id: "hours", header: t("payroll.table.hours"), cell: (item) => formatMinutes(item.minutes, zeroHours()) },
  { id: "type", header: t("common.label.type"), cell: (item) => tEnum("payroll.overtimeType", item.type) },
  { id: "amount", header: t("common.label.amount"), cell: (item) => formatMoney(item.amount), align: "right" },
];

const ATTENDANCE_COLUMNS: MiniTableColumn<AttendanceItem>[] = [
  { id: "period", header: t("payroll.table.period"), cell: (item) => formatDateRange(item.periodStart, item.periodEnd), width: "40%" },
  { id: "deficit", header: t("payroll.table.deficit"), cell: (item) => (item.deficitMinutes === 0 ? "-" : formatMinutes(-item.deficitMinutes)) },
  { id: "actual", header: t("payroll.table.actualHours"), cell: (item) => formatMinutes(item.actualMinutes, zeroHours()) },
];

const DEPENDENT_COLUMNS: MiniTableColumn<DependentItem>[] = [
  { id: "name", header: t("payroll.table.name"), cell: (item) => item.name, width: "60%" },
  { id: "relationship", header: t("payroll.table.relationship"), cell: (item) => tEnum("payroll.relationship", item.relationship) },
];

function DetailSkeleton() {
  return (
    <Card variant="bordered" className="flex flex-col gap-6" aria-busy>
      <div className="flex items-center gap-5">
        <Skeleton shape="circle" className="size-16" />
        <div className="flex flex-col gap-2.5">
          <Skeleton className="h-4 w-44" />
          <Skeleton className="h-3 w-28" />
        </div>
      </div>
      <div className="grid grid-cols-2 gap-x-8 gap-y-4">
        {Array.from({ length: 6 }, (_, index) => (
          <Skeleton key={index} className="h-3 w-3/4" />
        ))}
      </div>
      {Array.from({ length: 5 }, (_, index) => (
        <Skeleton key={index} shape="block" className="h-[72px] w-full rounded-card" />
      ))}
    </Card>
  );
}

export function EmployeePayrollDetailPage() {
  const t = useT();
  const { employeeId = "" } = useParams();
  const [params] = useSearchParams();
  const range = useMemo(() => readRange(params), [params]);
  const detail = useEmployeePayroll(employeeId, range);
  const [open, setOpen] = useState<string[]>(["attendance", "bank"]);
  const backTo = `/payroll/employee${rangeSearch(range)}`;

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <StickyTitle title={t("payroll.detail.title")} backTo={backTo} />
        {detail.isPending ? (
          <DetailSkeleton />
        ) : detail.isError ? (
          <EmptyState
            title={detail.error instanceof NotFoundError ? t("payroll.detail.notFoundTitle") : t("payroll.detail.loadErrorTitle")}
            description={detail.error instanceof NotFoundError ? t("payroll.detail.notFoundDescription") : t("payroll.detail.loadErrorDescription")}
            action={
              detail.error instanceof NotFoundError ? (
                <Button variant="secondary" onClick={() => history.back()}>
                  {t("payroll.detail.backToList")}
                </Button>
              ) : (
                <Button onClick={() => detail.refetch()}>{t("common.action.tryAgain")}</Button>
              )
            }
          />
        ) : (
          <DetailBody detail={detail.data} open={open} onOpenChange={setOpen} />
        )}
      </Card>
    </Page>
  );
}

function DetailBody({ detail, open, onOpenChange }: { detail: EmployeePayrollDetail; open: string[]; onOpenChange: (value: string[]) => void }) {
  const t = useT();
  const { employee, totals, profile } = detail;
  const actualMinutes = detail.attendance.reduce((total, item) => total + item.actualMinutes, 0);
  const dependentsCount = profile.dependents.length;
  const periodLabel = formatDateRange(detail.range.from, detail.range.to);
  const mayEditPay = useSession((state) => state.can("hr.payroll.edit"));
  const [salaryOpen, setSalaryOpen] = useState(false);

  return (
    <Card variant="bordered" className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-5">
        <Avatar name={employee.name} tint={employee.avatarTint} size="xl" />
        <div className="min-w-0 flex-1">
          <p className="truncate text-xl font-semibold text-ink">{employee.name}</p>
          <p className="mt-1 text-sm font-medium text-ink-3">{employee.jobTitle}</p>
        </div>
        {mayEditPay ? (
          <Button size="sm" variant="outline" leadingIcon={<Wallet />} onClick={() => setSalaryOpen(true)}>
            {t("payrollV2.salary.button")}
          </Button>
        ) : null}
      </div>
      <SalaryChangeDialog
        open={salaryOpen}
        onOpenChange={setSalaryOpen}
        employeeRef={employee.id}
        name={employee.name}
        inForce={profile.salaryInForce}
      />

      <KeyValueGrid
        labelWidth={156}
        items={[
          { label: t("payroll.detail.employeeStatus"), value: tEnum("common.employeeStatus", employee.status) },
          { label: t("common.label.jobTitle"), value: employee.jobTitle },
          { label: t("payroll.detail.employmentType"), value: tEnum("common.employmentType", employee.employmentType) },
          { label: t("payroll.detail.joinDate"), value: formatDate(employee.joinDate) },
          { label: t("payroll.detail.geofencing"), value: employee.office },
          { label: t("payroll.detail.lastWorkingDate"), value: profile.lastWorkingDate ? formatDate(profile.lastWorkingDate) : undefined },
          { label: t("payrollV2.salary.inForce"), value: profile.salaryInForce !== null ? somUnit(profile.salaryInForce) : undefined },
        ]}
      />

      {totals.periods === 0 ? (
        <EmptyState size="md" title={t("payroll.detail.emptyTitle")} description={t("payroll.detail.emptyDescription", { name: employee.name, period: periodLabel })} />
      ) : (
        <div className="flex flex-col gap-7">
          <SummaryRow label={t("payroll.detail.totalComp")} value={formatMoney(totals.totalComp)} />
          <StaticRow label={t("payroll.detail.salary")} value={formatMoney(totals.salary)} />
          <Accordion type="multiple" value={open} onValueChange={onOpenChange} className="gap-7">
            <SectionRow id="recurring" label={t("payroll.detail.recurring")} value={formatMoney(totals.recurring)}>
              <MiniTable columns={ITEM_COLUMNS} rows={detail.recurringItems} rowKey={(_, index) => `rec-${index}`} emptyLabel={t("payroll.detail.emptyRecurring")} />
            </SectionRow>
            <SectionRow id="one-off" label={t("payroll.detail.oneOff")} value={formatMoney(totals.oneOff)}>
              <MiniTable columns={ITEM_COLUMNS} rows={detail.oneOffItems} rowKey={(_, index) => `one-${index}`} emptyLabel={t("payroll.detail.emptyOneOff")} />
            </SectionRow>
            <SectionRow id="offset" label={t("payroll.detail.offset")} value={formatMoney(totals.offset)}>
              <MiniTable columns={ITEM_COLUMNS} rows={detail.offsetItems} rowKey={(_, index) => `off-${index}`} emptyLabel={t("payroll.detail.emptyOffset")} />
            </SectionRow>
            <SectionRow id="overtime" label={t("payroll.detail.overtime")} value={formatMoney(totals.overtime)}>
              <MiniTable columns={OVERTIME_COLUMNS} rows={detail.overtimeEntries} rowKey={(_, index) => `ot-${index}`} emptyLabel={t("payroll.detail.emptyOvertime")} />
            </SectionRow>
            <SectionRow id="attendance" label={t("payroll.detail.attendance")} value={formatMinutes(actualMinutes, zeroHours())}>
              <MiniTable columns={ATTENDANCE_COLUMNS} rows={detail.attendance} rowKey={(item) => item.periodStart} />
            </SectionRow>
            <SectionRow id="carry-over" label={t("payroll.detail.carryOver")} value={formatMinutes(detail.carryOverMinutes)}>
              <p className="text-sm font-medium text-ink-2">
                {detail.carryOverMinutes === 0
                  ? t("payroll.detail.carryOverNone")
                  : t("payroll.detail.carryOverSome", { hours: formatMinutes(detail.carryOverMinutes) })}
              </p>
            </SectionRow>
            <SectionRow id="dependents" label={t("payroll.detail.dependents")} value={dependentsCount === 0 ? t("common.label.no") : t("payroll.detail.dependentsCount", { count: dependentsCount })}>
              <MiniTable columns={DEPENDENT_COLUMNS} rows={profile.dependents} rowKey={(item) => item.name} emptyLabel={t("payroll.detail.emptyDependents")} />
            </SectionRow>
            <SectionRow id="bank" label={t("payroll.detail.bank")}>
              <div className="border-t border-line pt-5">
                <KeyValueGrid
                  labelWidth={156}
                  items={[
                    { label: t("payroll.bank.name"), value: profile.bank.bankName },
                    { label: t("payroll.bank.accountName"), value: profile.bank.accountName },
                    { label: t("payroll.bank.branch"), value: profile.bank.branch },
                    { label: t("payroll.bank.accountNumber"), value: profile.bank.accountNumber },
                    { label: t("payroll.bank.swift"), value: profile.bank.swift ?? undefined },
                    { label: t("payroll.bank.iban"), value: profile.bank.iban ?? undefined },
                  ]}
                />
              </div>
            </SectionRow>
          </Accordion>
        </div>
      )}
    </Card>
  );
}
