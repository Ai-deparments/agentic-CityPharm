// «Boshlash»: the first steps of a company that has just started (owner 26.11: «пустая база не должна выглядеть
// мёртвой»). Each step is the server's: done once its data exists. While nothing is set up it is a full card at the
// top; once some steps are done it folds into one line with the steps that are left.
import { Link } from "react-router";
import { Check, ChevronRight, ListChecks } from "lucide-react";
import { Button, Card, ProgressBar } from "@/components/ui";
import { useT, type MessageKey } from "@/i18n";
import { cn } from "@/lib/cn";
import type { BoshSetup, SetupStep } from "../api/bosh-api";
import type { DeskDrawer } from "./QuickActions";

const HREF: Record<SetupStep["key"], string> = {
  employees: "/employees",
  departments: "/settings/departments",
  offices: "/settings/offices",
  payroll: "/payroll/rules",
};
const IMPORT_HREF = "/employees/org-chart";      // the org structure page; its «Odoo’dan import» works only with Odoo's key

function countText(t: ReturnType<typeof useT>, step: SetupStep) {
  return t(`home.setup.${step.key}.count` as MessageKey, { count: step.count, points: step.points ?? 0 });
}

export function SetupCard({ setup, compact, onOpen }: { setup: BoshSetup; compact: boolean; onOpen: (drawer: DeskDrawer) => void }) {
  const t = useT();
  const left = setup.steps.filter((s) => !s.done);

  if (compact) {
    return (
      <Card padding="none" className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-4">
        <span className="flex items-center gap-2 text-sm font-semibold text-ink">
          <ListChecks className="size-[18px] text-ink-2" aria-hidden />
          {t("home.setup.left", { done: setup.done, total: setup.total })}
        </span>
        {left.map((step) => (
          <Link key={step.key} to={HREF[step.key]} className="inline-flex items-center gap-1 rounded-full bg-subtle px-3 py-1.5 text-sm font-medium text-ink-2 transition-colors duration-150 hover:bg-line hover:text-ink">
            {t(`home.setup.${step.key}` as MessageKey)}
            <ChevronRight className="size-3.5" aria-hidden />
          </Link>
        ))}
      </Card>
    );
  }

  const action = (step: SetupStep) => {
    if (step.done || !step.allowed) {
      return <Button asChild size="sm" variant="outline"><Link to={HREF[step.key]}>{t("home.setup.open")}</Link></Button>;
    }
    if (step.key === "employees") return <Button size="sm" onClick={() => onOpen("employee")}>{t("home.actions.addEmployee")}</Button>;
    if (step.key === "departments") return <Button size="sm" onClick={() => onOpen("department")}>{t("home.actions.addDepartment")}</Button>;
    return <Button asChild size="sm"><Link to={HREF[step.key]}>{t("home.setup.open")}</Link></Button>;
  };

  return (
    <Card padding="none" className="p-5 sm:p-6" aria-labelledby="home-setup">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <h2 id="home-setup" className="text-lg font-semibold text-ink">{t("home.setup.title")}</h2>
          <p className="mt-1 text-sm text-ink-3">{t("home.setup.subtitle")}</p>
        </div>
        <div className="flex w-full min-w-[180px] items-center gap-3 sm:w-auto">
          <ProgressBar value={setup.done} max={setup.total} tone="info" className="flex-1 sm:w-40" />
          <span className="shrink-0 text-sm font-semibold tabular-nums text-ink-2">{t("home.setup.progress", { done: setup.done, total: setup.total })}</span>
        </div>
      </div>
      <ol className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {setup.steps.map((step, index) => (
          <li key={step.key} className={cn("flex min-w-0 flex-col gap-3 rounded-2xl border border-line p-4", step.done && "bg-subtle/60")}>
            <div className="flex items-center gap-3">
              <span
                aria-hidden
                className={cn(
                  "grid size-8 shrink-0 place-items-center rounded-full text-sm font-bold tabular-nums",
                  step.done ? "bg-[var(--chart-ok)] text-white" : "border border-line-strong text-ink-2",
                )}
              >
                {step.done ? <Check className="size-4" strokeWidth={3} /> : index + 1}
              </span>
              <h3 className="min-w-0 text-[15px] font-semibold leading-5 text-ink">{t(`home.setup.${step.key}` as MessageKey)}</h3>
            </div>
            <p className="text-sm leading-5 text-ink-3">
              {t((step.key === "employees" && !step.odoo ? "home.setup.employees.hintNoOdoo" : `home.setup.${step.key}.hint`) as MessageKey)}
            </p>
            <p className={cn("text-xs font-semibold", step.done ? "text-[var(--chart-ok)]" : "text-ink-3")}>
              {step.done ? `${t("home.setup.done")} · ${countText(t, step)}` : countText(t, step)}
            </p>
            <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
              {action(step)}
              {step.key === "employees" && !step.done ? (
                step.odoo ? (
                  <Button asChild size="sm" variant="outline"><Link to={IMPORT_HREF}>{t("home.setup.employees.import")}</Link></Button>
                ) : (
                  // no Odoo key and no import from a file for HR employees: say so instead of a button to a dead end
                  <span className="text-xs font-medium text-ink-3" title={t("home.setup.employees.noOdooHint")}>{t("home.setup.employees.noOdoo")}</span>
                )
              ) : null}
            </div>
          </li>
        ))}
      </ol>
    </Card>
  );
}
