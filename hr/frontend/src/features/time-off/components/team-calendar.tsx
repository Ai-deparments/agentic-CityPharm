// Team Time Off — calendar view (frame 37): full-width month field + Sunday-first 7 × 6 grid with the day number top-right.
import { useMemo, useState } from "react";
import { eachDayOfInterval, endOfMonth, endOfWeek, format, isSameMonth, parseISO, startOfMonth, startOfWeek } from "date-fns";
import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { employeeById, employeeOr } from "@/lib/directory";
import { IconButton, Popover, PopoverContent, PopoverTrigger, Skeleton, controlShell } from "@/components/ui";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatMonthShort, formatMonthYear, formatWeekdayShort } from "@/lib/format";
import type { LeaveType, TimeOffRequest } from "../data/types";
import { toIso } from "../lib/dates";

/** Sunday-first weekday headers ("Ya", "Du", …) derived from the active locale. */
const WEEKDAYS = eachDayOfInterval({ start: startOfWeek(new Date(2023, 0, 1), { weekStartsOn: 0 }), end: endOfWeek(new Date(2023, 0, 1), { weekStartsOn: 0 }) }).map((day) => ({
  key: format(day, "i"),
  label: formatWeekdayShort(day),
}));
/** Twelve month labels for the picker grid (index = month number). */
const MONTHS = Array.from({ length: 12 }, (_, index) => formatMonthShort(new Date(2023, index, 1)));
const MAX_CHIPS = 2;

interface MonthFieldProps {
  month: string;
  onChange: (monthIso: string) => void;
}

/** The "April 2023" field opens a month picker (the reference shows the closed field only). */
function MonthField({ month, onChange }: MonthFieldProps) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const current = parseISO(month);
  const [year, setYear] = useState(current.getFullYear());

  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) setYear(current.getFullYear());
      }}
    >
      <PopoverTrigger asChild>
        <button type="button" aria-label={t("time-off.calendar.selectMonth")} className={cn(controlShell({}), "w-full justify-between text-left")}>
          <span className="text-sm font-medium text-ink">{formatMonthYear(current)}</span>
          <CalendarDays className="size-5 text-ink" strokeWidth={1.5} aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[300px]">
        <div className="flex items-center justify-between">
          <IconButton variant="ghost" aria-label={t("time-off.calendar.previousYear")} onClick={() => setYear((y) => y - 1)}>
            <ChevronLeft />
          </IconButton>
          <span className="text-sm font-semibold text-ink">{year}</span>
          <IconButton variant="ghost" aria-label={t("time-off.calendar.nextYear")} onClick={() => setYear((y) => y + 1)}>
            <ChevronRight />
          </IconButton>
        </div>
        <div className="mt-3 grid grid-cols-3 gap-2">
          {MONTHS.map((label, index) => {
            const active = year === current.getFullYear() && index === current.getMonth();
            return (
              <button
                key={index}
                type="button"
                aria-pressed={active}
                onClick={() => {
                  onChange(toIso(new Date(year, index, 1)));
                  setOpen(false);
                }}
                className={cn(
                  "h-10 rounded-sm text-sm font-medium transition-colors duration-150",
                  active ? "bg-brand text-white" : "text-ink hover:bg-subtle",
                )}
              >
                {label}
              </button>
            );
          })}
        </div>
      </PopoverContent>
    </Popover>
  );
}

interface TeamCalendarProps {
  month: string;
  onMonthChange: (monthIso: string) => void;
  requests: readonly TimeOffRequest[] | undefined;
  types: ReadonlyMap<string, LeaveType>;
  loading?: boolean;
  onRequestClick?: (request: TimeOffRequest) => void;
}

export function TeamCalendar({ month, onMonthChange, requests, types, loading = false, onRequestClick }: TeamCalendarProps) {
  const t = useT();
  const monthDate = parseISO(month);

  const days = useMemo(
    () => eachDayOfInterval({ start: startOfWeek(startOfMonth(monthDate), { weekStartsOn: 0 }), end: endOfWeek(endOfMonth(monthDate), { weekStartsOn: 0 }) }),
    [monthDate],
  );
  // Always draw six weeks like the reference.
  const cells = useMemo(() => {
    if (days.length >= 42) return days;
    const last = days[days.length - 1];
    if (!last) return days;
    const extra = eachDayOfInterval({ start: new Date(last.getFullYear(), last.getMonth(), last.getDate() + 1), end: new Date(last.getFullYear(), last.getMonth(), last.getDate() + (42 - days.length)) });
    return [...days, ...extra];
  }, [days]);

  const byDay = useMemo(() => {
    const map = new Map<string, TimeOffRequest[]>();
    for (const request of requests ?? []) {
      if (request.status === "REJECTED" || request.status === "CANCELLED") continue;
      for (const day of eachDayOfInterval({ start: parseISO(request.from), end: parseISO(request.to) })) {
        const key = toIso(day);
        map.set(key, [...(map.get(key) ?? []), request]);
      }
    }
    return map;
  }, [requests]);

  return (
    <div className="flex flex-col gap-6">
      <MonthField month={month} onChange={onMonthChange} />

      <div role="grid" aria-label={formatMonthYear(monthDate)} className="overflow-hidden rounded-card border border-line">
        <div role="row" className="grid grid-cols-7 bg-subtle">
          {WEEKDAYS.map((day) => (
            <div key={day.key} role="columnheader" className="flex h-14 items-center justify-center border-l border-line text-xs font-semibold text-ink-3 first:border-l-0">
              {day.label}
            </div>
          ))}
        </div>
        <div className="grid grid-cols-7">
          {cells.map((day) => {
            const key = toIso(day);
            const inMonth = isSameMonth(day, monthDate);
            const items = byDay.get(key) ?? [];
            return (
              <div key={key} role="gridcell" className="flex min-h-[108px] flex-col border-l border-t border-line p-2 first:border-l-0 [&:nth-child(7n+1)]:border-l-0">
                <span className={cn("self-end text-sm font-medium tabular-nums", inMonth ? "text-ink" : "text-ink-3/60")}>{format(day, "d")}</span>
                {loading ? (
                  <Skeleton className="mt-2 h-4 w-3/4" />
                ) : (
                  <div className="mt-1.5 flex flex-col gap-1">
                    {items.slice(0, MAX_CHIPS).map((request) => {
                      const person = employeeOr(request.employeeId, request.employeeName);
                      const type = types.get(request.typeId);
                      const pending = request.status === "PENDING";
                      const personName = person?.name ?? t("time-off.calendar.employee");
                      const typeName = type?.name ?? t("time-off.label.timeOff");
                      return (
                        <button
                          key={request.id}
                          type="button"
                          onClick={() => onRequestClick?.(request)}
                          title={`${personName} · ${typeName}`}
                          className={cn(
                            "truncate rounded-sm px-1.5 py-0.5 text-left text-[11px] font-semibold leading-4 transition-colors duration-150",
                            pending ? "bg-warn-soft text-warn hover:bg-warn-soft/70" : "bg-brand-soft text-brand hover:bg-brand-soft/70",
                          )}
                        >
                          {personName.split(" ")[0]} · {typeName}
                        </button>
                      );
                    })}
                    {items.length > MAX_CHIPS ? (
                      <span className="px-1.5 text-[11px] font-medium text-ink-3">{t("time-off.calendar.more", { count: items.length - MAX_CHIPS })}</span>
                    ) : null}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
