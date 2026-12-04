// Payroll tab (frame 26): summary grid, "Total Compensation" band, collapsible pay component rows.
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui";
import { KeyValueGrid } from "@/components/shared";
import { formatDate, formatMoney } from "@/lib/format";
import { tEnum, useT } from "@/i18n";
import type { EmployeeRecord, PayComponent } from "../../data/types";

const sum = (items: readonly PayComponent[]) => items.reduce((total, item) => total + item.amount, 0);

function ComponentList({ items, emptyText }: { items: readonly PayComponent[]; emptyText: string }) {
  if (items.length === 0) return <p className="text-sm font-medium text-ink-3">{emptyText}</p>;
  return (
    <ul className="flex flex-col divide-y divide-line">
      {items.map((item) => (
        <li key={item.id} className="flex items-center justify-between py-3 text-sm first:pt-0 last:pb-0">
          <span className="font-medium text-ink-2">{item.label}</span>
          <span className="font-semibold text-ink">{formatMoney(item.amount)}</span>
        </li>
      ))}
    </ul>
  );
}

function PayRow({ value, title, amount, children }: { value: string; title: string; amount: number; children: React.ReactNode }) {
  return (
    <AccordionItem value={value}>
      <AccordionTrigger>
        <span className="flex items-center justify-between gap-4 pr-4">
          <span className="text-lg font-semibold text-ink">{title}</span>
          <span className="text-lg font-semibold text-ink">{formatMoney(amount)}</span>
        </span>
      </AccordionTrigger>
      <AccordionContent>{children}</AccordionContent>
    </AccordionItem>
  );
}

export function PayrollTab({ employee }: { employee: EmployeeRecord }) {
  const t = useT();
  const { payroll } = employee;
  const employmentType = tEnum("common.employmentType", employee.employmentType);
  const recurring = sum(payroll.recurring);
  const oneOff = sum(payroll.oneOff);
  const total = payroll.salary + recurring + oneOff - payroll.offset;

  return (
    <div className="flex flex-col gap-6">
      <KeyValueGrid
        items={[
          { label: t("employees.payroll.employeeStatus"), value: tEnum("common.employeeStatus", employee.status) },
          { label: t("common.label.jobTitle"), value: employee.jobTitle },
          { label: t("employees.payroll.employmentType"), value: employmentType },
          { label: t("employees.payroll.jobDate"), value: formatDate(payroll.jobDate) },
          { label: t("employees.payroll.geofencing"), value: payroll.geofencingDate ? formatDate(payroll.geofencingDate) : null },
          { label: t("employees.payroll.lastWorkingDate"), value: payroll.lastWorkingDate ? formatDate(payroll.lastWorkingDate) : null },
        ]}
      />
      <div className="flex items-center justify-between rounded-card bg-app px-6 py-6">
        <span className="text-lg font-semibold text-ink">{t("employees.payroll.totalCompensation")}</span>
        <span className="text-xl font-bold text-ink">{formatMoney(total)}</span>
      </div>
      <Accordion type="multiple" className="gap-6">
        <PayRow value="salary" title={t("employees.payroll.salary")} amount={payroll.salary}>
          <div className="flex items-center justify-between text-sm">
            <span className="font-medium text-ink-2">{t("employees.payroll.baseSalary", { type: employmentType })}</span>
            <span className="font-semibold text-ink">{t("employees.payroll.perMonth", { amount: formatMoney(payroll.salary) })}</span>
          </div>
        </PayRow>
        <PayRow value="recurring" title={t("employees.payroll.recurring")} amount={recurring}>
          <ComponentList items={payroll.recurring} emptyText={t("employees.payroll.noRecurring")} />
        </PayRow>
        <PayRow value="one-off" title={t("employees.payroll.oneOff")} amount={oneOff}>
          <ComponentList items={payroll.oneOff} emptyText={t("employees.payroll.noOneOff")} />
        </PayRow>
        <PayRow value="offset" title={t("employees.payroll.offset")} amount={payroll.offset}>
          <p className="text-sm font-medium text-ink-3">{t("employees.payroll.offsetDescription")}</p>
        </PayRow>
      </Accordion>
    </div>
  );
}
