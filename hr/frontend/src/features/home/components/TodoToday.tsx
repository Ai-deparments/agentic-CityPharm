// «Bugun nima qilish kerak» (ux-0412): the top of Home — at most five large rows, each one thing a person has to do
// today, with who it is about and a plain verb on a button («Javob berish», «Koʻrib chiqish»). Rows come from the
// server (bosh.py `today`) only with their section's right and only when not zero; the most pressing come first, the
// rest open with «Yana N ta». Nothing waiting is one calm sentence, not an empty table.
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { AlarmClock, CalendarClock, CalendarX2, Cake, ChevronDown, ChevronRight, ClipboardPen, Hourglass, Lock, Smile, UserSearch } from "lucide-react";
import { monthLong } from "@/components/shared/charts";
import { useT, type MessageKey } from "@/i18n";
import { cn } from "@/lib/cn";
import type { Bosh, TodayKey, TodayRow } from "../api/bosh-api";
import { IconDot, dayMonth } from "./desk-kit";

const ICON: Record<TodayKey, ReactNode> = {
  late: <AlarmClock />,
  absent: <CalendarX2 />,
  corrections: <ClipboardPen />,
  timeOff: <CalendarClock />,
  closeMonth: <Lock />,
  probation: <Hourglass />,
  candidates: <UserSearch />,
  birthdays: <Cake />,
};

/** Most pressing first: today's people at work, then answers people wait for, then the month and the slow things. */
const ORDER: readonly TodayKey[] = ["late", "absent", "timeOff", "corrections", "candidates", "closeMonth", "probation", "birthdays"];

/** Rows whose note is a day ("29 noyabr"); for candidates the note is the vacancy. */
const DATED: ReadonlySet<TodayKey> = new Set(["timeOff", "probation", "birthdays", "corrections"]);

const SHOWN = 5;

const monthName = (month: string) => (month ? monthLong(`${month}-01`) : "");

function Row({ row, today }: { row: TodayRow; today: string }) {
  const t = useT();
  const title = row.key === "closeMonth" ? t("home.today.closeMonth", { month: monthName(row.month ?? "") }) : t(`home.today.${row.key}` as MessageKey);
  const names = row.people.map((p) =>
    p.note ? `${p.name} · ${DATED.has(row.key) ? (p.note === today ? t("home.today.todayWord") : dayMonth(p.note, today)) : p.note}` : p.name,
  );
  const rest = row.count - row.people.length;
  const detail = row.key === "closeMonth" ? t("home.today.closeMonth.hint") : names.join(", ") + (rest > 0 ? ` ${t("home.today.more", { count: rest })}` : "");
  return (
    <li>
      <Link
        to={row.href}
        className="group flex flex-col gap-3 rounded-card border border-line bg-surface p-4 shadow-card transition-colors duration-150 hover:border-line-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand sm:flex-row sm:items-center sm:gap-4 sm:p-5"
      >
        <span className="flex min-w-0 flex-1 items-start gap-4">
          <IconDot tone={row.tone} className="size-12 [&_svg]:size-6">{ICON[row.key]}</IconDot>
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="text-lg font-bold leading-snug text-ink">{title}</span>
              {row.key !== "closeMonth" ? (
                <span
                  className={cn(
                    "rounded-full px-2.5 py-0.5 text-sm font-bold tabular-nums",
                    row.tone === "bad" ? "bg-danger-soft text-[var(--chart-bad)]" : "bg-subtle text-ink",
                  )}
                >
                  {t("home.today.people", { count: row.count })}
                </span>
              ) : null}
            </span>
            <span className="mt-1 line-clamp-2 text-base leading-snug text-ink-2">{detail}</span>
          </span>
        </span>
        <span className="inline-flex h-11 shrink-0 items-center justify-center gap-1.5 self-stretch rounded-xl bg-primary px-4 text-base font-semibold text-primary-fg transition-colors duration-150 group-hover:bg-primary-hover sm:self-center">
          {t(`home.todo.action.${row.key}` as MessageKey)}
          <ChevronRight className="size-5" aria-hidden />
        </span>
      </Link>
    </li>
  );
}

export function TodoToday({ desk }: { desk: Bosh }) {
  const t = useT();
  const [all, setAll] = useState(false);
  const rows = [...desk.today].sort((a, b) => ORDER.indexOf(a.key) - ORDER.indexOf(b.key));
  const shown = all ? rows : rows.slice(0, SHOWN);
  const hidden = rows.length - shown.length;

  return (
    <section aria-labelledby="home-todo" className="flex flex-col gap-3">
      <h2 id="home-todo" className="text-xl font-bold text-ink sm:text-2xl">{t("home.todo.title")}</h2>
      {rows.length ? (
        <>
          <ul className="flex flex-col gap-3">
            {shown.map((row) => (
              <Row key={row.key} row={row} today={desk.asOf} />
            ))}
          </ul>
          {hidden > 0 ? (
            <button
              type="button"
              onClick={() => setAll(true)}
              className="inline-flex h-11 items-center gap-2 self-start rounded-xl border border-line-strong bg-surface px-4 text-base font-semibold text-ink transition-colors duration-150 hover:bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              <ChevronDown className="size-5" aria-hidden />
              {t("home.todo.more", { count: hidden })}
            </button>
          ) : null}
        </>
      ) : (
        <div className="flex items-center gap-4 rounded-card bg-surface p-5 shadow-card">
          <IconDot tone="good" className="size-12 [&_svg]:size-6"><Smile /></IconDot>
          <p className="text-base text-ink-2">{t("home.today.empty")}</p>
        </div>
      )}
    </section>
  );
}
