// «Reyting» (owner 21.11): a card per employee — the total in its square with the grade, name, job, branch, the radar
// of the axes, each axis' score (a link to its HR section), tags and «Koʻrish» to the person's full page (tab Reyting).
// Every number comes from GET /api/hr/reyting; the page filters by asking the server again and counts nothing.
import { useDeferredValue, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ChevronLeft, ChevronRight, LayoutGrid, List, Search } from "lucide-react";
import { Alert, Avatar, Badge, Button, Card, IconButton, Input, Select, SegmentedControl, Skeleton } from "@/components/ui";
import { EmptyState, Page, PageHeader } from "@/components/shared";
import { DistributionBar, SOFT } from "@/components/shared/charts";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { HttpError } from "@/lib/http";
import { useRating, type RatingFilters } from "../reyting/api";
import { linkFor, pick } from "../reyting/lib";
import { currentMonth, shiftMonth } from "../reyting/month";
import { AxisRows, AxisScore, Formula, Radar, ScoreBox, useLocale } from "../reyting/parts";
import type { AxisMeta, Grade, RatedPerson, RatingSort } from "../reyting/types";

type View = "grid" | "list";
const GRADES: Grade[] = ["alo", "yaxshi", "orta", "past"];
/** One colour per grade, by meaning (owner 26.11): aʼlo strong green → yaxshi quieter green → oʻrta amber → past red →
 * no score grey. The same tokens as the cabinet's charts. */
const GRADE_COLOR: Record<Grade | "none", string> = {
  alo: SOFT.ok, yaxshi: SOFT.okQuiet, orta: SOFT.warn, past: SOFT.bad, none: SOFT.none,
};
const DOT: Record<Grade | "none", string> = {
  alo: "bg-[var(--chart-ok)]", yaxshi: "bg-[var(--chart-ok-quiet)]", orta: "bg-[var(--chart-warn)]", past: "bg-[var(--chart-bad)]", none: "bg-[var(--chart-none)]",
};

/** How the month's people spread over the grades — a soft bar with its legend, or one sentence when nobody has a score
 * yet (never a row of zeros). */
function GradeSpread({ grades, noScore }: { grades: Record<Grade, number>; noScore: number }) {
  const t = useT();
  const scored = GRADES.reduce((n, g) => n + (grades[g] ?? 0), 0);
  if (scored === 0) {
    return (
      <div className="flex flex-col gap-2 rounded-2xl border border-dashed border-line px-4 py-3 text-sm text-ink-2 sm:flex-row sm:items-center sm:justify-between">
        <p>{t("reyting.spread.empty")}</p>
        <Link to="/attendance/employee" className="shrink-0 font-semibold text-brand hover:underline">{t("reyting.spread.emptyLink")}</Link>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <DistributionBar
        ariaLabel={t("reyting.spread.label")}
        items={[...GRADES.map((g) => ({ key: g, label: t(`reyting.summary.${g}`), value: grades[g] ?? 0, color: GRADE_COLOR[g] })),
          { key: "none", label: t("reyting.summary.none"), value: noScore, color: GRADE_COLOR.none }]}
      />
      <p className="text-xs text-ink-3">{t("reyting.totalShort")}</p>
    </div>
  );
}

const fullPage = (p: RatedPerson, month: string) => `/employees/${encodeURIComponent(p.ref)}?tab=reyting&month=${month}`;

function PersonCard({ person, axes, month }: { person: RatedPerson; axes: AxisMeta[]; month: string }) {
  const t = useT();
  return (
    <Card padding="none" className="flex min-w-0 flex-col p-5">
      <div className="flex items-start gap-4">
        <ScoreBox score={person.score} grade={person.grade} />
        <div className="min-w-0 flex-1">
          <p className="truncate text-base font-bold text-ink" title={person.name}>{person.name}</p>
          <p className="truncate text-sm text-ink-2">{person.job || "—"}</p>
          <p className="mt-1 truncate text-xs text-ink-3">
            {person.hiredAt ? t("reyting.hired", { date: formatDate(person.hiredAt) }) : null}
          </p>
        </div>
      </div>
      <div className="mx-auto mt-3 w-full max-w-[220px]">
        <Radar axes={axes} values={person.axes} size={200} labels={false} />
      </div>
      <div className="mt-3">
        <AxisRows axes={axes} person={person} month={month} compact />
      </div>
      <div className="mt-auto pt-4">
      <div className="flex items-center gap-2 border-t border-line pt-4">
        <div className="flex min-w-0 flex-1 flex-wrap gap-1.5">
          {person.department ? <Badge tone="neutral" caps={false} size="sm" className="max-w-full truncate">{person.department}</Badge> : null}
          {person.office ? <Badge tone="neutral" caps={false} size="sm" className="max-w-full truncate">{person.office}</Badge> : null}
        </div>
        <Button asChild size="sm" variant="secondary">
          <Link to={fullPage(person, month)}>{t("reyting.open")}</Link>
        </Button>
      </div>
      </div>
    </Card>
  );
}

function ListView({ people, axes, month }: { people: RatedPerson[]; axes: AxisMeta[]; month: string }) {
  const t = useT();
  const locale = useLocale();
  return (
    <Card padding="none" className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-left">
        <thead>
          <tr className="border-b border-line text-xs font-semibold text-ink-3">
            <th className="px-5 py-3">{t("reyting.col.person")}</th>
            <th className="px-3 py-3">{t("reyting.col.score")}</th>
            {axes.map((a) => (
              <th key={a.key} className="px-3 py-3">
                <span className="inline-flex items-center gap-0.5">{pick(locale, a.label)}<Formula axis={a} className="size-5" /></span>
              </th>
            ))}
            <th className="px-5 py-3" />
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {people.map((p) => (
            <tr key={p.id} className="align-middle">
              <td className="px-5 py-3">
                <div className="flex min-w-0 items-center gap-3">
                  <Avatar name={p.name} src={p.avatarUrl || null} size="sm" />
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-ink">{p.name}</p>
                    <p className="truncate text-xs text-ink-3">{[p.job, p.office].filter(Boolean).join(" · ") || "—"}</p>
                  </div>
                </div>
              </td>
              <td className="px-3 py-3">
                <span className="inline-flex items-center gap-2">
                  <span className={cn("size-2 rounded-full", DOT[p.grade ?? "none"])} aria-hidden />
                  <span className="text-base font-bold tabular-nums text-ink">{p.score ?? "—"}</span>
                  <span className="text-xs font-semibold text-ink-3">{p.grade ? t(`reyting.grade.${p.grade}`) : ""}</span>
                </span>
              </td>
              {axes.map((a) => (
                <td key={a.key} className="px-3 py-3">
                  <Link to={linkFor(a, p.ref, month)} title={t("reyting.goTo", { axis: pick(locale, a.label) })} className="hover:underline underline-offset-2">
                    <AxisScore value={p.axes[a.key]} />
                  </Link>
                </td>
              ))}
              <td className="px-5 py-3 text-right">
                <Button asChild size="sm" variant="secondary"><Link to={fullPage(p, month)}>{t("reyting.open")}</Link></Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

export function ReytingPage() {
  const t = useT();
  const locale = useLocale();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const filters: RatingFilters = {
    month: params.get("month") || currentMonth(),
    office: params.get("office") || "",
    department: params.get("department") || "",
    q: useDeferredValue(q),
    sort: (["score", "-score", "name"].includes(params.get("sort") ?? "") ? params.get("sort") : "score") as RatingSort,
  };
  const view: View = params.get("view") === "list" ? "list" : "grid";
  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };
  const { data, isLoading, isError, error, isFetching } = useRating(filters);
  const forbidden = error instanceof HttpError && error.status === 403;
  const axes = data?.axes ?? [];
  const scoredAxes = useMemo(() => axes.filter((a) => a.scored), [axes]);

  const officeOptions = [{ value: "", label: t("reyting.allOffices") }, ...(data?.options.offices ?? []).map((o) => ({ value: String(o.id), label: o.name }))];
  const departmentOptions = [{ value: "", label: t("reyting.allDepartments") }, ...(data?.options.departments ?? []).map((o) => ({ value: String(o.id), label: o.name }))];
  const sortOptions: { value: RatingSort; label: string }[] = [
    { value: "score", label: t("reyting.sort.score") },
    { value: "-score", label: t("reyting.sort.scoreAsc") },
    { value: "name", label: t("reyting.sort.name") },
  ];
  const monthLabel = data ? pick(locale, data.label) : filters.month;

  return (
    <Page className="p-4 sm:p-8">
      <PageHeader
        title={t("reyting.title")}
        subtitle={data ? t("reyting.subtitle", { month: monthLabel, count: data.count }) : " "}
        actions={
          <div className="flex items-center gap-1">
            <IconButton variant="outline" tone="neutral" aria-label={t("reyting.prevMonth")} onClick={() => set("month", shiftMonth(filters.month, -1))}><ChevronLeft /></IconButton>
            <span className="min-w-[128px] text-center text-sm font-semibold text-ink">{monthLabel}</span>
            <IconButton variant="outline" tone="neutral" aria-label={t("reyting.nextMonth")} disabled={filters.month >= currentMonth()} onClick={() => set("month", shiftMonth(filters.month, 1))}><ChevronRight /></IconButton>
          </div>
        }
      />

      <div className="flex flex-wrap items-center gap-3">
        <Input className="w-full" wrapperClassName="w-full sm:w-64" size="sm" leading={<Search />} placeholder={t("reyting.search")}
               value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("reyting.search")} />
        <div className="w-[calc(50%-6px)] sm:w-48"><Select size="sm" options={officeOptions} value={filters.office} onValueChange={(v) => set("office", v)} aria-label={t("reyting.label.office")} /></div>
        <div className="w-[calc(50%-6px)] sm:w-48"><Select size="sm" options={departmentOptions} value={filters.department} onValueChange={(v) => set("department", v)} aria-label={t("reyting.label.department")} /></div>
        <div className="w-[calc(100%-96px)] sm:w-52"><Select size="sm" options={sortOptions} value={filters.sort} onValueChange={(v) => set("sort", v === "score" ? "" : v)} aria-label={t("reyting.label.sort")} /></div>
        <SegmentedControl<View>
          variant="icon" size="sm" className="ml-auto"
          options={[{ value: "grid", icon: <LayoutGrid />, ariaLabel: t("reyting.view.grid") }, { value: "list", icon: <List />, ariaLabel: t("reyting.view.list") }]}
          value={view} onValueChange={(v) => set("view", v === "grid" ? "" : v)} aria-label={t("reyting.label.view")}
        />
      </div>

      {data && data.people.length > 0 ? <GradeSpread grades={data.grades} noScore={data.noScore} /> : null}

      {forbidden ? (
        <Alert tone="info">{t("reyting.forbidden")}</Alert>
      ) : isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {Array.from({ length: 6 }, (_, i) => <Skeleton key={i} shape="block" className="h-[420px] w-full rounded-card" />)}
        </div>
      ) : isError || !data ? (
        <Card padding="lg"><EmptyState title={t("reyting.loadError")} size="md" /></Card>
      ) : data.people.length === 0 ? (
        <Card padding="lg"><EmptyState title={t("reyting.empty.title")} description={t("reyting.empty.description")} size="md" /></Card>
      ) : view === "list" ? (
        <div className={cn(isFetching && "opacity-70 transition-opacity")}><ListView people={data.people} axes={axes} month={data.month} /></div>
      ) : (
        <div className={cn("grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4", isFetching && "opacity-70 transition-opacity")}>
          {data.people.map((p) => <PersonCard key={p.id} person={p} axes={axes} month={data.month} />)}
        </div>
      )}

      {data && scoredAxes.length > 0 ? (
        <Card padding="none" className="p-5">
          <p className="text-sm font-semibold text-ink">{t("reyting.howCounted")}</p>
          <ul className="mt-3 grid gap-x-6 gap-y-2 md:grid-cols-2">
            {axes.map((a) => (
              <li key={a.key} className="text-sm text-ink-2"><b className="font-semibold text-ink">{pick(locale, a.label)}.</b> {pick(locale, a.formula)}</li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-ink-3">{t("reyting.totalRule")}</p>
          {!axes.some((a) => a.money) ? <p className="mt-1 text-xs text-ink-3">{t("reyting.moneyHidden")}</p> : null}
        </Card>
      ) : null}
    </Page>
  );
}
