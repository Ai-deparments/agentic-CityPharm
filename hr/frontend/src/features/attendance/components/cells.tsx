// Small table cells shared by the attendance tables.
import { ChevronDown, MapPin } from "lucide-react";
import { Badge, Popover, PopoverContent, PopoverTrigger, type BadgeProps } from "@/components/ui";
import { tEnum, useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { formatDuration } from "../data/time";
import { timezoneLabel, type AttendanceRecord, type RecordStatus } from "../data/types";

/** "Chilonzor, Toshkent" + gray map-pin (frames 45, 47). */
export function LocationCell({ place }: { place: string | null }) {
  if (!place) return <span>-</span>;
  return (
    <span className="inline-flex items-center gap-2.5 whitespace-nowrap">
      {place}
      <MapPin className="size-3.5 shrink-0 text-icon" strokeWidth={1.5} aria-hidden />
    </span>
  );
}

/** "08:00 (GMT+5)" */
export function ClockCell({ time }: { time: string | null }) {
  return <span className="whitespace-nowrap">{time ? `${time} ${timezoneLabel()}` : "-"}</span>;
}

const STATUS_TONE: Record<RecordStatus, NonNullable<BadgeProps["tone"]>> = { PENDING: "warn", APPROVED: "success", REJECTED: "danger" };

export function StatusBadge({ status }: { status: RecordStatus | null }) {
  if (!status) return <span>-</span>;
  return (
    <Badge tone={STATUS_TONE[status]} fixed>
      {tEnum("attendance.status", status)}
    </Badge>
  );
}

/** Date cell with the expander chevron for split-shift days: opens a popover listing every clock session. */
export function DateCell({ record }: { record: AttendanceRecord }) {
  const t = useT();
  const expandable = record.sessions.length > 1;
  if (!expandable) return <span className="whitespace-nowrap">{formatDate(record.date)}</span>;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={t("attendance.sessions.show", { count: record.sessions.length, date: formatDate(record.date) })}
          className={cn("group/expand -ml-6 inline-flex items-center gap-2 whitespace-nowrap rounded-sm text-left text-xs font-medium text-ink outline-none", "transition-colors duration-150 hover:text-brand focus-visible:shadow-focus")}
        >
          <ChevronDown className="size-4 shrink-0 text-ink transition-transform duration-200 group-data-[state=open]/expand:rotate-180" strokeWidth={2} aria-hidden />
          {formatDate(record.date)}
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-[360px]" padding="sm">
        <p className="px-2 pb-2 pt-1 text-xs font-semibold text-ink-2">{t("attendance.sessions.title", { date: formatDate(record.date) })}</p>
        <ul className="flex flex-col">
          {record.sessions.map((session, index) => (
            <li key={`${session.clockIn}-${index}`} className="flex items-center justify-between gap-4 rounded-sm px-2 py-2 text-xs text-ink hover:bg-subtle/60">
              <span className="font-semibold">{t("attendance.sessions.item", { index: index + 1 })}</span>
              <span className="tabular-nums">
                {session.clockIn} – {session.clockOut ?? "…"} {timezoneLabel()}
              </span>
              <span className="text-ink-3">{session.clockOut ? formatDuration(toMinutes(session.clockOut) - toMinutes(session.clockIn)) : t("attendance.sessions.open")}</span>
            </li>
          ))}
        </ul>
        {record.note ? <p className="mt-1 border-t border-line px-2 pt-2 text-xs text-ink-2">{t("attendance.sessions.note", { note: record.note })}</p> : null}
      </PopoverContent>
    </Popover>
  );
}

const toMinutes = (hhmm: string) => {
  const [h = "0", m = "0"] = hhmm.split(":");
  return Number(h) * 60 + Number(m);
};
