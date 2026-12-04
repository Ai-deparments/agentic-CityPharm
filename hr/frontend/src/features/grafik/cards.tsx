// The cabinet's chart cards (owner 26.11): one card per question — how many people, who came and left, attendance,
// hiring, lessons, the payroll fund. Every number is the server's (api.ts); a card the person may not see hides itself,
// an empty one says in one sentence why it is empty and where that data comes from — never a row of zeros.
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { ArrowUpRight, BookOpenCheck, Clock3, Inbox, Users, Wallet } from "lucide-react";
import { Card, SegmentedControl, Skeleton } from "@/components/ui";
import { BarList, DistributionBar, SOFT, SOFT_CATEGORICAL, SoftAreaChart, SoftBarChart, compactNumber, dayLong, dayShort, monthLong, monthShort, type BarListRow } from "@/components/shared/charts";
import { useT, type MessageKey } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatInteger, formatMoney, formatPercent } from "@/lib/format";
import { isRefused, useGrafik, type Named } from "./api";

// ------------------------------------------------------------------ chrome
interface ChartCardProps {
  title: ReactNode;
  hint?: ReactNode;
  icon: ReactNode;
  actions?: ReactNode;
  href?: string;
  className?: string;
  children: ReactNode;
}

export function ChartCard({ title, hint, icon, actions, href, className, children }: ChartCardProps) {
  const t = useT();
  return (
    <Card padding="none" className={cn("flex min-w-0 flex-col p-5 sm:p-6", className)}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
        <div className="flex min-w-0 items-start gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-subtle text-ink-2 [&_svg]:size-[18px]" aria-hidden>{icon}</span>
          <div className="min-w-0">
            <h3 className="text-base font-semibold text-ink">{title}</h3>
            {hint ? <p className="mt-0.5 text-xs leading-5 text-ink-3">{hint}</p> : null}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {actions}
          {href ? (
            <Link to={href} aria-label={t("grafik.open")} title={t("grafik.open")}
                  className="grid size-8 place-items-center rounded-full text-ink-3 transition-colors duration-150 hover:bg-subtle hover:text-ink [&_svg]:size-4">
              <ArrowUpRight />
            </Link>
          ) : null}
        </div>
      </div>
      <div className="mt-5 flex min-w-0 flex-1 flex-col">{children}</div>
    </Card>
  );
}

function SoftEmpty({ text, link, to }: { text: string; link?: string; to?: string }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-line px-6 py-10 text-center">
      <span className="grid size-10 place-items-center rounded-full bg-subtle text-ink-3 [&_svg]:size-5" aria-hidden><Inbox /></span>
      <p className="max-w-[420px] text-sm leading-6 text-ink-2">{text}</p>
      {link && to ? <Link to={to} className="text-sm font-semibold text-brand hover:underline">{link}</Link> : null}
    </div>
  );
}

function Loading({ height = 220 }: { height?: number }) {
  return <Skeleton shape="block" className="w-full rounded-2xl" style={{ height }} />;
}

function Failed() {
  const t = useT();
  return <p className="py-10 text-center text-sm text-ink-3">{t("grafik.loadError")}</p>;
}

/** One figure beside a chart: a small label over a number. */
function Figure({ label, value, tone }: { label: ReactNode; value: ReactNode; tone?: "bad" | "warn" }) {
  return (
    <div className="min-w-0">
      <p className="truncate text-xs text-ink-3">{label}</p>
      <p className={cn("mt-0.5 text-xl font-bold tabular-nums text-ink", tone === "bad" && "text-[var(--chart-bad)]", tone === "warn" && "text-[var(--chart-warn)]")}>{value}</p>
    </div>
  );
}

const named = (t: ReturnType<typeof useT>, row: Named) => (row.other ? t("grafik.other") : row.name === "—" || !row.name ? t("grafik.noName") : row.name);

// ------------------------------------------------------------------ staff
type Months = "6" | "12" | "24";

export function XodimlarDinamikaCard({ className }: { className?: string }) {
  const t = useT();
  const [months, setMonths] = useState<Months>("12");
  const q = useGrafik("xodimlar", { months });
  if (isRefused(q.error)) return null;
  const rows = (q.data?.months ?? []).map((m) => ({ ...m }));
  return (
    <ChartCard
      className={className}
      icon={<Users />}
      title={t("grafik.xodimlar.title")}
      hint={t("grafik.xodimlar.hint")}
      href="/employees"
      actions={
        <SegmentedControl<Months> size="sm" value={months} onValueChange={setMonths}
          options={(["6", "12", "24"] as const).map((v) => ({ value: v, label: t(`grafik.months.${v}` as MessageKey) }))} />
      }
    >
      {q.isPending ? <Loading height={240} /> : q.isError || !q.data ? <Failed /> : (
        <>
          <div className="mb-3 flex flex-wrap gap-x-8 gap-y-2">
            <Figure label={t("grafik.xodimlar.now")} value={formatInteger(q.data.total)} />
            <Figure label={t("grafik.series.joined")} value={`+${formatInteger(rows.reduce((s, r) => s + r.joined, 0))}`} />
            <Figure label={t("grafik.series.left")} value={`−${formatInteger(rows.reduce((s, r) => s + r.left, 0))}`} />
          </div>
          <SoftAreaChart
            data={rows}
            xKey="monthStart"
            xTick={monthShort}
            height={230}
            ariaLabel={t("grafik.xodimlar.aria")}
            series={[{ key: "headcount", label: t("grafik.series.headcount"), color: SOFT.brand }]}
            tooltipTitle={(r) => monthLong(String(r.monthStart))}
            tooltipExtra={(r) => [
              { color: SOFT.ok, label: t("grafik.series.joined"), value: `+${formatInteger(Number(r.joined))}` },
              { color: SOFT.bad, label: t("grafik.series.left"), value: `−${formatInteger(Number(r.left))}` },
            ]}
          />
        </>
      )}
    </ChartCard>
  );
}

export function KelganKetganCard({ className }: { className?: string }) {
  const t = useT();
  const q = useGrafik("xodimlar", { months: "12" });
  if (isRefused(q.error)) return null;
  const rows = q.data?.months ?? [];
  const empty = rows.every((r) => r.joined === 0 && r.left === 0);
  return (
    <ChartCard className={className} icon={<Users />} title={t("grafik.flow.title")} href="/employees">
      {q.isPending ? <Loading /> : q.isError || !q.data ? <Failed /> : empty ? <SoftEmpty text={t("grafik.flow.empty")} /> : (
        <>
          <Legend items={[{ label: t("grafik.series.joined"), color: SOFT.ok }, { label: t("grafik.series.left"), color: SOFT.bad }]} />
          <SoftBarChart
            data={rows}
            xKey="monthStart"
            xTick={monthShort}
            stacked={false}
            maxBarSize={14}
            ariaLabel={t("grafik.flow.aria")}
            series={[{ key: "joined", label: t("grafik.series.joined"), color: SOFT.ok }, { key: "left", label: t("grafik.series.left"), color: SOFT.bad }]}
            tooltipTitle={(r) => monthLong(String(r.monthStart))}
          />
        </>
      )}
    </ChartCard>
  );
}

function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <ul className="mb-2 flex flex-wrap gap-x-5 gap-y-1.5">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-2 text-xs font-medium text-ink-2">
          <span className="size-2.5 rounded-full" style={{ background: i.color }} aria-hidden />{i.label}
        </li>
      ))}
    </ul>
  );
}

type Split = "office" | "department" | "status";
const STATUS_COLOR: Record<string, string> = {
  ACTIVE: SOFT.ok, ONBOARDING: SOFT_CATEGORICAL[0], PROBATION: SOFT_CATEGORICAL[4], ON_LEAVE: SOFT_CATEGORICAL[3], OFFBOARDING: SOFT.bad,
};

export function XodimlarTarkibiCard({ className }: { className?: string }) {
  const t = useT();
  const [by, setBy] = useState<Split>("office");
  const q = useGrafik("xodimlar", { months: "12" });
  if (isRefused(q.error)) return null;
  const d = q.data;
  let rows: BarListRow[] = [];
  if (d) {
    if (by === "status") {
      rows = d.byStatus.map((s) => ({
        id: s.key, label: t(`grafik.status.${s.key}` as MessageKey), value: formatInteger(s.count),
        parts: [{ key: s.key, label: s.key, value: s.count, color: STATUS_COLOR[s.key] ?? SOFT.none }],
      }));
    } else {
      rows = (by === "office" ? d.byOffice : d.byDepartment).map((r, i) => ({
        id: `${i}-${r.name}`, label: named(t, r), value: formatInteger(r.count),
        parts: [{ key: "n", label: named(t, r), value: r.count, color: r.other ? SOFT.none : SOFT.brand }],
      }));
    }
  }
  const byLabel = t(`grafik.split.${by}` as MessageKey);
  return (
    <ChartCard
      className={className}
      icon={<Users />}
      title={t("grafik.split.title")}
      href="/employees"
      actions={
        <SegmentedControl<Split> size="sm" value={by} onValueChange={setBy}
          options={(["office", "department", "status"] as const).map((v) => ({ value: v, label: t(`grafik.split.${v}` as MessageKey) }))} />
      }
    >
      {q.isPending ? <Loading /> : q.isError || !d ? <Failed /> : rows.length === 0 ? <SoftEmpty text={t("grafik.flow.empty")} /> : (
        <BarList key={by} rows={rows} ariaLabel={t("grafik.split.aria", { by: byLabel })} />
      )}
    </ChartCard>
  );
}

// ------------------------------------------------------------------ attendance
export function DavomatCard({ className, href = "/attendance" }: { className?: string; href?: string }) {
  const t = useT();
  const q = useGrafik("davomat");
  if (isRefused(q.error)) return null;
  const d = q.data;
  return (
    <ChartCard className={className} icon={<Clock3 />} title={t("grafik.davomat.title")} hint={t("grafik.davomat.hint")} href={href}>
      {q.isPending ? <Loading /> : q.isError || !d ? <Failed /> : !d.hasData ? <SoftEmpty text={t("grafik.davomat.empty")} /> : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <div className="min-w-0">
            <div className="mb-3 flex flex-wrap gap-x-8 gap-y-2">
              <Figure label={t("grafik.davomat.late")} value={formatInteger(d.totals.late)} tone={d.totals.late ? "warn" : undefined} />
              <Figure label={t("grafik.davomat.absent")} value={formatInteger(d.totals.absent)} tone={d.totals.absent ? "bad" : undefined} />
              <Figure label={t("grafik.davomat.latePercent")} value={d.totals.latePercent === null ? "—" : formatPercent(d.totals.latePercent)} />
            </div>
            <Legend items={[{ label: t("grafik.davomat.late"), color: SOFT.warn }, { label: t("grafik.davomat.absent"), color: SOFT.bad }]} />
            <SoftBarChart
              data={d.days}
              xKey="date"
              xTick={dayShort}
              height={200}
              maxBarSize={12}
              ariaLabel={t("grafik.davomat.aria")}
              series={[{ key: "late", label: t("grafik.davomat.late"), color: SOFT.warn }, { key: "absent", label: t("grafik.davomat.absent"), color: SOFT.bad }]}
              tooltipTitle={(r) => dayLong(String(r.date))}
              tooltipExtra={(r) => [{ color: SOFT.muted, label: t("grafik.davomat.onTime"), value: formatInteger(Number(r.onTime)) }]}
            />
          </div>
          <div className="min-w-0">
            <p className="mb-3 text-sm font-semibold text-ink">{t("grafik.davomat.byDep")}</p>
            <BarList
              ariaLabel={t("grafik.davomat.byDep")}
              rows={d.byDepartment.map((r) => ({
                id: r.name,
                label: r.name === "—" ? t("grafik.noName") : r.name,
                value: `${formatInteger(r.late)} · ${formatInteger(r.absent)}`,
                parts: [
                  { key: "late", label: t("grafik.davomat.late"), value: r.late, color: SOFT.warn },
                  { key: "absent", label: t("grafik.davomat.absent"), value: r.absent, color: SOFT.bad },
                ],
              }))}
            />
          </div>
        </div>
      )}
    </ChartCard>
  );
}

// ------------------------------------------------------------------ hiring
const sourceLabel = (t: ReturnType<typeof useT>, row: Named) => {
  if (row.other) return t("grafik.other");
  if (!row.name) return t("grafik.source.none");
  if (["TELEGRAM", "HH", "MANUAL"].includes(row.name)) return t(`grafik.source.${row.name}` as MessageKey);
  return row.name;
};

export function YollashCard({ className, href = "/recruitment" }: { className?: string; href?: string }) {
  const t = useT();
  const q = useGrafik("yollash");
  if (isRefused(q.error)) return null;
  const d = q.data;
  const empty = d && d.total === 0 && d.reserve === 0;
  return (
    <ChartCard className={className} icon={<Inbox />} title={t("grafik.yollash.title")} hint={t("grafik.yollash.hint")} href={href}>
      {q.isPending ? <Loading /> : q.isError || !d ? <Failed /> : empty ? (
        <SoftEmpty text={t("grafik.yollash.empty")} link={t("grafik.yollash.emptyLink")} to="/recruitment" />
      ) : (
        <div className="flex flex-col gap-6">
          <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
            <Figure label={t("grafik.yollash.openJobs")} value={formatInteger(d.openJobs)} />
            <Figure label={t("grafik.yollash.places")} value={formatInteger(d.openPlaces)} />
            <Figure label={t("grafik.yollash.reserve")} value={formatInteger(d.reserve)} />
            <Figure label={t("grafik.yollash.rejected")} value={formatInteger(d.rejected)} />
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <BarList
              ariaLabel={t("grafik.yollash.stagesAria")}
              max={Math.max(1, ...d.stages.map((s) => s.count))}
              rows={d.stages.map((s, i) => ({
                id: `${i}-${s.name}`, label: s.name, value: formatInteger(s.count),
                parts: [{ key: "n", label: s.name, value: s.count, color: s.kind === "HIRED" ? SOFT.ok : SOFT.brand }],
              }))}
            />
            <div className="flex min-w-0 flex-col gap-5">
              <div>
                <p className="mb-3 text-sm font-semibold text-ink">{t("grafik.yollash.sources")}</p>
                <DistributionBar
                  ariaLabel={t("grafik.yollash.sources")}
                  items={d.sources.map((s, i) => ({ key: `${i}`, label: sourceLabel(t, s), value: s.count, color: s.other || !s.name ? SOFT.none : SOFT_CATEGORICAL[i % 6] }))}
                />
              </div>
              {d.months.some((m) => m.count > 0) ? (
                <div>
                  <p className="mb-1 text-sm font-semibold text-ink">{t("grafik.yollash.months")}</p>
                  <SoftBarChart
                    data={d.months}
                    xKey="monthStart"
                    xTick={monthShort}
                    height={150}
                    maxBarSize={22}
                    ariaLabel={t("grafik.yollash.monthsAria")}
                    series={[{ key: "count", label: t("grafik.yollash.applications"), color: SOFT.brand }]}
                    tooltipTitle={(r) => monthLong(String(r.monthStart))}
                  />
                </div>
              ) : null}
            </div>
          </div>
        </div>
      )}
    </ChartCard>
  );
}

// ------------------------------------------------------------------ lessons
export function DarslarCard({ className, href = "/materiallar/darslar" }: { className?: string; href?: string }) {
  const t = useT();
  const q = useGrafik("darslar");
  if (isRefused(q.error)) return null;
  const d = q.data;
  const parts = (r: { passed: number; failed: number; inProgress: number; waiting: number }) => [
    { key: "passed", label: t("grafik.darslar.passed"), value: r.passed, color: SOFT.ok },
    { key: "failed", label: t("grafik.darslar.failed"), value: r.failed, color: SOFT.bad },
    { key: "inProgress", label: t("grafik.darslar.inProgress"), value: r.inProgress, color: SOFT.brand },
    { key: "waiting", label: t("grafik.darslar.waiting"), value: r.waiting, color: SOFT.none },
  ];
  return (
    <ChartCard className={className} icon={<BookOpenCheck />} title={t("grafik.darslar.title")} hint={t("grafik.darslar.hint")} href={href}>
      {q.isPending ? <Loading /> : q.isError || !d ? <Failed /> : d.totals.total === 0 ? (
        <SoftEmpty text={t("grafik.darslar.empty")} link={t("grafik.darslar.emptyLink")} to="/materiallar" />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
          <div className="flex min-w-0 flex-col gap-5">
            <Figure label={t("grafik.darslar.average")} value={d.averageScore === null ? "—" : formatInteger(d.averageScore)} />
            <DistributionBar ariaLabel={t("grafik.darslar.aria")} items={parts(d.totals)} />
          </div>
          <BarList
            ariaLabel={t("grafik.darslar.aria")}
            rows={d.byDepartment.map((r) => ({
              id: r.name, label: r.name === "—" ? t("grafik.noName") : r.name,
              value: `${formatInteger(r.passed)} / ${formatInteger(r.total)}`, parts: parts(r),
            }))}
          />
        </div>
      )}
    </ChartCard>
  );
}

// ------------------------------------------------------------------ payroll (only with the payroll right: else 403 → hidden)
export function IshhaqiCard({ className, compact = false }: { className?: string; compact?: boolean }) {
  const t = useT();
  const q = useGrafik("ishhaqi");
  if (isRefused(q.error)) return null;
  const d = q.data;
  const open = "var(--chart-open-month)";
  const empty = d && d.months.every((m) => m.total === 0);
  return (
    <ChartCard className={className} icon={<Wallet />} title={t("grafik.ishhaqi.title")} hint={t("grafik.ishhaqi.hint")} href={compact ? undefined : "/payroll/employee"}>
      {q.isPending ? <Loading /> : q.isError || !d ? <Failed /> : empty ? <SoftEmpty text={t("grafik.ishhaqi.empty")} /> : (
        <div className={cn("grid gap-6", !compact && "lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]", compact && "lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]")}>
          <div className="min-w-0">
            <Legend items={[{ label: t("grafik.ishhaqi.closed"), color: SOFT.brand }, { label: t("grafik.ishhaqi.open"), color: open }]} />
            <SoftBarChart
              data={d.months}
              xKey="monthStart"
              xTick={monthShort}
              height={compact ? 180 : 210}
              maxBarSize={30}
              ariaLabel={t("grafik.ishhaqi.aria")}
              series={[{ key: "total", label: t("grafik.ishhaqi.total"), color: SOFT.brand }]}
              colorOf={(r) => (r.status === "CLOSED" ? SOFT.brand : open)}
              valueFormat={(v) => formatMoney(v)}
              tooltipTitle={(r) => `${monthLong(String(r.monthStart))} · ${t(r.status === "CLOSED" ? "grafik.ishhaqi.closed" : "grafik.ishhaqi.open")}`}
              tooltipExtra={(r) => [{ label: t("grafik.people", { n: Number(r.count) }), value: "" }]}
            />
          </div>
          <div className="min-w-0">
            <p className="mb-3 text-sm font-semibold text-ink">{t("grafik.ishhaqi.byFilial")}</p>
            <BarList
              ariaLabel={t("grafik.ishhaqi.byFilial")}
              rows={d.byFilial.map((f) => ({
                id: f.name, label: f.name === "—" ? t("grafik.noName") : f.name, hint: t("grafik.people", { n: f.count }),
                value: compactNumber(f.total), parts: [{ key: "n", label: f.name, value: f.total, color: SOFT.brand }],
              }))}
            />
          </div>
        </div>
      )}
    </ChartCard>
  );
}
