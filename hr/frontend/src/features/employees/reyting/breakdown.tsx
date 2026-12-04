// The rating on the employee's own page (tab «Reyting»): the same radar, the total, and each axis with the numbers it
// was counted from (days, lateness, tasks, test scores, so'm), its formula and a link to its HR section.
import { useState } from "react";
import { useSearchParams } from "react-router";
import { Link } from "react-router";
import { ArrowUpRight, ChevronLeft, ChevronRight } from "lucide-react";
import { Alert, Card, IconButton, Skeleton } from "@/components/ui";
import { EmptyState } from "@/components/shared";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { HttpError } from "@/lib/http";
import { useRatingOne } from "./api";
import { linkFor, pick } from "./lib";
import { AxisScore, Formula, Radar, ScoreBox, factText, useLocale } from "./parts";
import { currentMonth, shiftMonth } from "./month";
import type { AxisMeta, RatedPerson } from "./types";

function AxisBlock({ axis, person, month }: { axis: AxisMeta; person: RatedPerson; month: string }) {
  const t = useT();
  const locale = useLocale();
  const v = person.axes[axis.key];
  return (
    <section className="flex min-w-0 flex-col gap-3 rounded-xl border border-line p-4">
      <div className="flex items-center gap-2">
        <Link to={linkFor(axis, person.ref, month)} className="group flex min-w-0 flex-1 items-center gap-1 font-semibold text-ink hover:underline underline-offset-2"
              title={t("reyting.goTo", { axis: pick(locale, axis.label) })}>
          <span className="truncate">{pick(locale, axis.label)}</span>
          <ArrowUpRight className="size-4 shrink-0 text-ink-3 group-hover:text-ink" aria-hidden />
        </Link>
        <Formula axis={axis} />
        <AxisScore value={v} className={v?.status === "ok" ? "text-base" : undefined} />
      </div>
      {v && v.facts.length > 0 ? (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
          {v.facts.map((f) => (
            <div key={f.key} className="min-w-0">
              <dt className="text-xs leading-snug text-ink-3">{pick(locale, f.label)}</dt>
              <dd className="break-words text-sm font-semibold tabular-nums text-ink">{factText(f, t)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {v?.note ? <p className="text-xs text-ink-3">{pick(locale, v.note)}</p> : null}
    </section>
  );
}

export function RatingBreakdown({ employeeRef }: { employeeRef: string }) {
  const t = useT();
  const locale = useLocale();
  const [params] = useSearchParams();             // ?month= from the rating's «Koʻrish»: the same month opens
  const [month, setMonth] = useState(() => {
    const asked = params.get("month") ?? "";
    return /^\d{4}-(0[1-9]|1[0-2])$/.test(asked) && asked <= currentMonth() ? asked : currentMonth();
  });
  const { data, isLoading, isError, error } = useRatingOne(employeeRef, month);
  const person = data?.person;
  const axes = data?.axes ?? [];
  const forbidden = error instanceof HttpError && error.status === 403;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-lg font-bold text-ink">{t("reyting.block.title", { month: data ? pick(locale, data.label) : month })}</h3>
          <p className="mt-1 text-sm text-ink-2">{t("reyting.block.subtitle")}</p>
        </div>
        <div className="flex items-center gap-1">
          <IconButton variant="outline" tone="neutral" aria-label={t("reyting.prevMonth")} onClick={() => setMonth((m) => shiftMonth(m, -1))}><ChevronLeft /></IconButton>
          <IconButton variant="outline" tone="neutral" aria-label={t("reyting.nextMonth")} onClick={() => setMonth((m) => shiftMonth(m, 1))} disabled={month >= currentMonth()}><ChevronRight /></IconButton>
        </div>
      </div>
      {isLoading ? (
        <div className="grid gap-5 md:grid-cols-[260px_minmax(0,1fr)]"><Skeleton shape="block" className="h-60 w-full rounded-card" /><Skeleton shape="block" className="h-60 w-full rounded-card" /></div>
      ) : forbidden ? (
        <Alert tone="info">{t("reyting.forbidden")}</Alert>
      ) : isError || !person ? (
        <Card padding="lg"><EmptyState title={t("reyting.loadError")} size="md" /></Card>
      ) : (
        <>
          <div className="grid items-center gap-5 md:grid-cols-[minmax(0,300px)_minmax(0,1fr)]">
            <div className="mx-auto w-full max-w-[300px]"><Radar axes={axes} values={person.axes} size={300} /></div>
            <div className="flex items-center gap-4">
              <ScoreBox score={person.score} grade={person.grade} size="lg" />
              <div className="min-w-0">
                <p className="text-sm font-semibold text-ink">{t("reyting.score")}</p>
                <p className="mt-1 text-sm text-ink-2">{person.counted ? t("reyting.counted", { n: person.counted }) : t("reyting.countedNone")}</p>
                <p className="mt-2 max-w-prose text-xs text-ink-3">{t("reyting.totalRule")}</p>
              </div>
            </div>
          </div>
          <div className={cn("grid gap-3 sm:grid-cols-2", axes.length > 4 && "xl:grid-cols-3")}>
            {axes.map((a) => <AxisBlock key={a.key} axis={a} person={person} month={data!.month} />)}
          </div>
          {!axes.some((a) => a.money) ? <p className="text-xs text-ink-3">{t("reyting.moneyHidden")}</p> : null}
        </>
      )}
    </div>
  );
}
