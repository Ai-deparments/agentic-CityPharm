// A month of one person's attendance: the totals, the pay numbers exactly as the payroll sheet has them (the server
// computes them with the sheet's own function) and every day. Used for "Oyim" and, read-only, for HR's person screen.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { Day, Month } from "@/api/types";
import { Card, ErrorState, Pill, Skeleton } from "@/components/ui";
import { CorrectionPill, KindPill, Line, SectionTitle, Tile } from "@/components/bits";
import { t } from "@/i18n";
import { formatDayMonth, formatDuration, formatSom, shiftMonth } from "@/lib/format";
import { cn } from "@/lib/cn";

const MAX_BACK = 12;

export function MonthView({ current, load, queryKey, onDay }: {
  current: string;                                         // the company's month now, yyyy-MM
  load: (month: string) => Promise<Month>;
  queryKey: (month: string) => readonly unknown[];
  onDay?: (day: Day) => void;                              // a past day tapped (the correction request)
}) {
  const [month, setMonth] = useState(current);
  const query = useQuery({ queryKey: queryKey(month), queryFn: () => load(month) });
  const index = (m: string) => Number(m.slice(0, 4)) * 12 + Number(m.slice(5, 7));
  const back = index(current) - index(month);
  const data = query.data;

  return (
    <>
      <div className="mb-3 flex items-center gap-2">
        <button type="button" aria-label={t("month.prev")} disabled={back >= MAX_BACK} onClick={() => setMonth(shiftMonth(month, -1))} className="press grid size-11 place-items-center rounded-full bg-surface shadow-card disabled:opacity-40">
          <ChevronLeft size={20} aria-hidden />
        </button>
        <p className="flex-1 text-center text-[17px] font-bold">{data?.label ?? "…"}</p>
        <button type="button" aria-label={t("month.next")} disabled={month >= current} onClick={() => setMonth(shiftMonth(month, 1))} className="press grid size-11 place-items-center rounded-full bg-surface shadow-card disabled:opacity-40">
          <ChevronRight size={20} aria-hidden />
        </button>
      </div>

      {query.isError && <ErrorState onRetry={() => void query.refetch()} />}
      {!data && !query.isError && (
        <div role="status" aria-label="Yuklanmoqda" className="flex flex-col gap-3">
          <div className="grid grid-cols-4 gap-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[60px] rounded-control" />)}</div>
          <Card><Skeleton className="h-4 w-1/2" /><Skeleton className="mt-3 h-4 w-4/5" /><Skeleton className="mt-3 h-4 w-3/5" /></Card>
        </div>
      )}

      {data && (
        <>
          <div className="grid grid-cols-4 gap-2">
            <Tile label={t("month.workdays")} value={data.summary.workdays} />
            <Tile label={t("month.came")} value={data.summary.came} tone="success" />
            <Tile label={t("month.late")} value={data.summary.late} tone={data.summary.late ? "info" : undefined} />
            <Tile label={t("month.absent")} value={data.summary.absent} tone={data.summary.absent ? "danger" : undefined} />
          </div>
          {(data.summary.lateMin > 0 || data.summary.autoClosed > 0) && (
            <p className="mt-2 px-1 text-[13px] text-ink-2">
              {data.summary.lateMin > 0 && t("month.lateMin", { n: data.summary.lateMin })}
              {data.summary.lateMin > 0 && data.summary.autoClosed > 0 && " · "}
              {data.summary.autoClosed > 0 && t("month.autoClosed", { n: data.summary.autoClosed })}
            </p>
          )}

          <SectionTitle aside={data.sheet && <Pill tone={data.sheet.status === "CLOSED" ? "neutral" : "info"}>{data.sheet.status === "CLOSED" ? t("month.sheetClosed") : t("month.open")}</Pill>}>
            {t("month.sheet")}
          </SectionTitle>
          <Card className="py-2">
            {data.sheet ? (
              <>
                <Line label={t("month.oklad")} value={formatSom(data.sheet.oklad)} />
                <Line label={t("month.kelmagan")} value={`${data.sheet.kelmagan} / ${data.sheet.ishKuni}`} tone={data.sheet.kelmagan ? "danger" : undefined} />
                <Line label={t("month.ushlanma")} value={data.sheet.ushlanma ? `− ${formatSom(data.sheet.ushlanma)}` : formatSom(0)} tone={data.sheet.ushlanma ? "danger" : undefined} />
                <div className="mt-1 border-t border-line pt-1">
                  <Line label={t("month.okladDavomat")} value={formatSom(data.sheet.okladDavomat)} strong />
                </div>
                {data.sheet.status === "OPEN" && <p className="pb-1 pt-1 text-[12px] text-ink-3">{t("month.sheetOpen")}</p>}
              </>
            ) : (
              <p className="py-2 text-ink-2">{t("month.noSheet")}</p>
            )}
          </Card>

          <SectionTitle>{t("month.days")}</SectionTitle>
          {onDay && <p className="-mt-1 mb-2 px-1 text-[13px] text-ink-3">{t("month.tapHint")}</p>}
          <Card className="px-0 py-1">
            {data.days.filter((d) => d.kind !== "FUTURE").reverse().map((d) => (
              <DayRow key={d.date} day={d} onTap={onDay && d.kind !== "TODAY" ? () => onDay(d) : undefined} />
            ))}
          </Card>
        </>
      )}
    </>
  );
}

function DayRow({ day, onTap }: { day: Day; onTap?: () => void }) {
  const quiet = day.kind === "OFF" || day.kind === "HOLIDAY";
  const body = (
    <>
      <span className={cn("w-12 shrink-0", quiet && "text-ink-3")}>
        <span className="block text-[15px] font-bold tabular-nums">{formatDayMonth(day.date)}</span>
        <span className="block text-[12px] font-semibold text-ink-2">{t(`wd.${day.weekday}` as "wd.1")}</span>
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-1.5">
          <KindPill kind={day.kind} />
          {day.autoClosed && <Pill tone="danger">{t("today.autoClosed")}</Pill>}
          {day.correction && <CorrectionPill status={day.correction} />}
        </span>
        {(day.in || day.out) && (
          <span className="mt-1 block text-[13px] tabular-nums text-ink-2">
            {day.in ?? "—"} – {day.out ?? "—"}
            {day.workedMin > 0 && ` · ${formatDuration(day.workedMin)}`}
          </span>
        )}
      </span>
      {day.lateMin ? <span className="shrink-0 text-[13px] font-bold tabular-nums text-violet">+{day.lateMin} daq</span> : null}
    </>
  );
  const cls = "flex min-h-14 w-full items-center gap-3 border-b border-line px-4 py-2 text-left last:border-b-0";
  return onTap ? (
    <button type="button" onClick={onTap} className={cn("press", cls)}>{body}</button>
  ) : (
    <div className={cls}>{body}</div>
  );
}
