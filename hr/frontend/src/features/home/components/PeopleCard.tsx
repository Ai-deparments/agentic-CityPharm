// «Xodimlar» in short: how many work now, who came and left this month, the last six months, by department. The full
// list is the Xodimlar page (a link), not a table here. A percent only when there was someone to compare with.
import type { ReactNode } from "react";
import { Link } from "react-router";
import { ArrowRight, Users } from "lucide-react";
import { Button, Card } from "@/components/ui";
import { BarList, SOFT, SoftAreaChart, monthLong, monthShort } from "@/components/shared/charts";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatInteger, formatPercent } from "@/lib/format";
import type { BoshPeople } from "../api/bosh-api";
import { IconDot } from "./desk-kit";

function Stat({ label, value, tone }: { label: ReactNode; value: ReactNode; tone?: "ok" | "bad" }) {
  return (
    <div className="min-w-0">
      <p className="truncate text-xs text-ink-3">{label}</p>
      <p className={cn("mt-1 text-xl font-bold tabular-nums text-ink", tone === "ok" && "text-[var(--chart-ok)]", tone === "bad" && "text-[var(--chart-bad)]")}>{value}</p>
    </div>
  );
}

export function PeopleCard({ people, canAdd, onAdd, className }: { people: BoshPeople; canAdd: boolean; onAdd: () => void; className?: string }) {
  const t = useT();
  const delta = people.deltaPercent;
  const chips = ([
    ["probation", people.onProbation],
    ["onLeave", people.onLeave],
    ["onboarding", people.onboarding],
    ["offboarding", people.offboarding],
  ] as const).filter(([, n]) => n > 0);

  return (
    <Card padding="none" className={cn("p-5 sm:p-6", className)} aria-labelledby="home-people">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <IconDot><Users /></IconDot>
          <h2 id="home-people" className="pt-1.5 text-lg font-semibold text-ink">{t("home.people.title")}</h2>
        </div>
        <Link to="/employees" className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-semibold text-brand transition-colors duration-150 hover:bg-subtle">
          {t("home.people.list")} <ArrowRight className="size-4" aria-hidden />
        </Link>
      </div>

      {people.total === 0 && people.months.every((m) => m.headcount === 0) ? (
        <div className="mt-5 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-dashed border-line px-5 py-5">
          <p className="max-w-[520px] text-sm leading-6 text-ink-2">{t("home.people.empty")}</p>
          {canAdd ? <Button size="sm" onClick={onAdd}>{t("home.actions.addEmployee")}</Button> : null}
        </div>
      ) : (
        <div className="mt-5 grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:gap-8">
          <div className="min-w-0">
            <div className="grid grid-cols-3 gap-4">
              <Stat label={t("home.people.total")} value={formatInteger(people.total)} />
              <Stat label={t("home.people.joined")} value={`+${formatInteger(people.joined)}`} tone={people.joined ? "ok" : undefined} />
              <Stat label={t("home.people.left")} value={`−${formatInteger(people.left)}`} tone={people.left ? "bad" : undefined} />
            </div>
            {delta !== null && delta !== 0 ? (
              <p className="mt-2 text-xs text-ink-3">
                <b className={cn("font-semibold tabular-nums", delta > 0 ? "text-[var(--chart-ok)]" : "text-[var(--chart-bad)]")}>
                  {delta > 0 ? "+" : "−"}{formatPercent(Math.abs(delta))}
                </b>{" "}
                {t("home.people.vsMonthStart")}
              </p>
            ) : null}
            {chips.length ? (
              <div className="mt-4 flex flex-wrap gap-2">
                {chips.map(([key, n]) => (
                  <span key={key} className="inline-flex items-center gap-1.5 rounded-full bg-subtle px-3 py-1 text-xs text-ink-2">
                    {t(`home.people.${key}`)} <b className="font-semibold tabular-nums text-ink">{formatInteger(n)}</b>
                  </span>
                ))}
              </div>
            ) : null}
            <p className="mt-5 text-xs font-medium text-ink-3">{t("home.people.trend")}</p>
            <SoftAreaChart
              data={people.months}
              xKey="monthStart"
              xTick={monthShort}
              height={150}
              ariaLabel={t("home.people.trendAria")}
              series={[{ key: "headcount", label: t("home.people.total"), color: SOFT.brand }]}
              tooltipTitle={(r) => monthLong(String(r.monthStart))}
            />
          </div>
          <div className="min-w-0">
            <p className="mb-3 text-sm font-semibold text-ink">{t("home.people.byDepartment")}</p>
            <BarList
              ariaLabel={t("home.people.byDepartment")}
              rows={people.byDepartment.map((d, i) => ({
                id: `${i}-${d.name}`,
                label: d.other ? t("grafik.other") : !d.name || d.name === "—" ? t("grafik.noName") : d.name,
                value: formatInteger(d.count),
                parts: [{ key: "n", label: d.name, value: d.count, color: SOFT.brand }],
              }))}
            />
          </div>
        </div>
      )}
    </Card>
  );
}
