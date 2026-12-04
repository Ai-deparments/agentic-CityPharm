// «Tezkor amallar»: the things an HR lead does most, as large plain buttons. Each shows only with its right (the
// server's `can`); the form or page it opens checks that right again on the server.
import type { ReactNode } from "react";
import { Link } from "react-router";
import { BriefcaseBusiness, Building2, CalendarCheck2, FileSpreadsheet, UserPlus, WalletCards } from "lucide-react";
import { useLocaleStore, useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { sheetExcelUrl, type Bosh } from "../api/bosh-api";
import { IconDot, SectionTitle, monthText } from "./desk-kit";

export type DeskDrawer = "employee" | "department" | "job";

const TILE =
  "group flex min-h-[116px] min-w-0 flex-col justify-between gap-4 rounded-card bg-surface p-4 text-left shadow-card " +
  "transition-[box-shadow,transform] duration-150 ease-out hover:-translate-y-px hover:shadow-raised active:translate-y-0 " +
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand sm:p-5";

function Tile({ icon, title, hint }: { icon: ReactNode; title: string; hint: string }) {
  return (
    <>
      <IconDot tone="brand" className="size-10 [&_svg]:size-5">{icon}</IconDot>
      <span className="min-w-0">
        <span className="block text-[15px] font-semibold leading-5 text-ink">{title}</span>
        <span className="mt-1 block line-clamp-2 text-xs text-ink-3">{hint}</span>
      </span>
    </>
  );
}

export function QuickActions({ desk, onOpen }: { desk: Bosh; onOpen: (drawer: DeskDrawer) => void }) {
  const t = useT();
  const locale = useLocaleStore((s) => s.locale);
  const { can, money } = desk;
  const month = money?.month ?? desk.asOf.slice(0, 7);
  const attendanceHref = desk.scope === "ALL" ? "/attendance/employee" : "/attendance/team";

  const items: { key: string; node: ReactNode }[] = [];
  if (can.addEmployee) items.push({ key: "emp", node: (
    <button type="button" className={TILE} onClick={() => onOpen("employee")}>
      <Tile icon={<UserPlus />} title={t("home.actions.addEmployee")} hint={t("home.actions.addEmployee.hint")} />
    </button>) });
  if (can.addDepartment) items.push({ key: "dep", node: (
    <button type="button" className={TILE} onClick={() => onOpen("department")}>
      <Tile icon={<Building2 />} title={t("home.actions.addDepartment")} hint={t("home.actions.addDepartment.hint")} />
    </button>) });
  if (can.openJob) items.push({ key: "job", node: (
    <button type="button" className={TILE} onClick={() => onOpen("job")}>
      <Tile icon={<BriefcaseBusiness />} title={t("home.actions.openJob")} hint={t("home.actions.openJob.hint")} />
    </button>) });
  if (can.attendance) items.push({ key: "att", node: (
    <Link to={attendanceHref} className={TILE}>
      <Tile icon={<CalendarCheck2 />} title={t("home.actions.attendance")} hint={t("home.actions.attendance.hint")} />
    </Link>) });
  if (can.payroll) items.push({ key: "pay", node: (
    <Link to={`/payroll/employee?month=${month}`} className={TILE}>
      <Tile icon={<WalletCards />} title={t("home.actions.payroll")} hint={money ? monthText(money.label) : month} />
    </Link>) });
  if (can.payrollExcel) items.push({ key: "xls", node: (
    <a href={sheetExcelUrl(month, locale)} className={TILE}>
      <Tile icon={<FileSpreadsheet />} title={t("home.actions.excel")} hint={t("home.actions.excel.hint")} />
    </a>) });

  if (!items.length) return null;
  return (
    <section aria-labelledby="home-actions" className="flex flex-col gap-3">
      <SectionTitle><span id="home-actions">{t("home.actions.title")}</span></SectionTitle>
      <div className={cn("grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4", items.length >= 5 ? "xl:grid-cols-6" : "xl:grid-cols-4")}>
        {items.map((i) => <div key={i.key} className="contents">{i.node}</div>)}
      </div>
    </section>
  );
}
