// «Smena» (owner 21.11; 03.12 reworked): who is at work right now, by branch. The counters on top are the filters —
// «Smenada», «Kechikdi», «Kelmagan» (a working day, no mark, NOT on an approved leave), «Taʼtilda», «Ketgan» — and each
// branch names its people under them: arrival time, schedule, minutes late, where they marked and their last action.
// «Kun lentasi» shows the day's marks in time order. Live by polling every 15 s (useShift). A name opens the person's
// full page (/employees/<id>), never a modal.
import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { format } from "date-fns";
import { MapPin } from "lucide-react";
import { Avatar, Badge, Card, CardHeader, SegmentedControl, Select } from "@/components/ui";
import { EmptyState, Page, PageHeader } from "@/components/shared";
import { useT } from "@/i18n";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { useShift } from "../api/hooks";
import { formatDuration } from "../data/time";
import type { ShiftAbsent, ShiftAction, ShiftBoard, ShiftFeedItem, ShiftOnLeave, ShiftPerson, ShiftTotals } from "../data/types";

type T = ReturnType<typeof useT>;
type Filter = "all" | "on" | "late" | "absent" | "leave" | "left";
type View = "list" | "feed";

function actionText(t: T, a: ShiftAction): string {
  const title = a.title ?? "";
  if (a.kind === "lesson_finished" && a.score != null) return t("attendance.smena.action.lesson_finishedScore", { title, score: a.score });
  return t(`attendance.smena.action.${a.kind}`, { title });
}

function placeText(t: T, p: ShiftPerson["place"]): string {
  if (p.where === "unchecked") return t("attendance.smena.place.unchecked");
  if (p.where === "inside") return p.distanceM != null ? t("attendance.smena.place.insideAt", { distance: p.distanceM }) : t("attendance.smena.place.inside");
  return p.distanceM != null && p.radiusM != null
    ? t("attendance.smena.place.outsideAt", { distance: p.distanceM, radius: p.radiusM })
    : t("attendance.smena.place.outside");
}

const count = (totals: ShiftTotals | undefined, f: Filter): number => {
  if (!totals) return 0;
  switch (f) {
    case "on":
      return totals.on;
    case "late":
      return totals.late;
    case "absent":
      return totals.notYet;
    case "leave":
      return totals.leave;
    case "left":
      return totals.left;
    default:
      return totals.on + totals.left + totals.notYet + totals.leave;
  }
};

const FILTERS: Filter[] = ["all", "on", "late", "absent", "leave", "left"];
const FILTER_TONE: Record<Filter, string> = {
  all: "text-ink",
  on: "text-brand",
  late: "text-warn",
  absent: "text-danger",
  leave: "text-violet",
  left: "text-ink-2",
};

function Counter({ filter, value, active, onClick, loading, t }: { filter: Filter; value: number; active: boolean; onClick: () => void; loading: boolean; t: T }) {
  const label = t(`attendance.smena.filter.${filter}`);
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      aria-label={t("attendance.smena.filterAria", { label })}
      className={cn(
        "flex min-w-0 flex-col items-start gap-1 rounded-card border bg-surface px-4 py-3 text-left shadow-card transition-colors duration-150",
        active ? "border-ink bg-subtle" : "border-line hover:border-line-strong",
      )}
    >
      <span className="truncate text-sm font-medium text-ink-2">{label}</span>
      <span className={cn("text-2xl font-bold tabular-nums leading-8", FILTER_TONE[filter], loading && "opacity-40")}>{loading ? "–" : value}</span>
    </button>
  );
}

function Selfie({ person, t }: { person: ShiftPerson; t: T }) {
  const src = person.photo;
  if (!src) return <Avatar name={person.name} size="lg" title={t("attendance.smena.noPhoto")} />;
  return (
    <a href={src} target="_blank" rel="noreferrer" className="block size-12 shrink-0 overflow-hidden rounded-full bg-subtle" title={t("attendance.smena.photoAlt", { name: person.name })}>
      <img src={src} alt={t("attendance.smena.photoAlt", { name: person.name })} className="size-full object-cover" loading="lazy" />
    </a>
  );
}

function Name({ id, name, job, t }: { id: number; name: string; job: string; t: T }) {
  return (
    <div className="min-w-0">
      <Link to={`/employees/${id}`} className="block truncate font-semibold text-ink hover:underline" aria-label={t("attendance.smena.openPerson", { name })}>
        {name}
      </Link>
      <p className="truncate text-sm text-ink-3">{job || "—"}</p>
    </div>
  );
}

function PersonRow({ person, t }: { person: ShiftPerson; t: T }) {
  const left = person.status === "left";
  return (
    <li className={cn("grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 py-4 md:grid-cols-[auto_minmax(0,1.2fr)_minmax(0,1.1fr)_minmax(0,1.2fr)] md:items-center", left && "opacity-60")}>
      <Selfie person={person} t={t} />
      <Name id={person.id} name={person.name} job={person.job} t={t} />
      <div className="col-start-2 flex min-w-0 flex-col gap-1 md:col-start-auto">
        <p className="text-sm font-semibold tabular-nums text-ink">
          {left ? t("attendance.smena.worked", { time: person.since, out: person.out ?? "—" }) : t("attendance.smena.came", { time: person.since })}
          <span className="ml-2 font-medium text-ink-3">{formatDuration(person.workedMin)}</span>
        </p>
        <p className="text-sm tabular-nums text-ink-3">{t("attendance.smena.schedule", { schedule: person.schedule })}</p>
        <div className="flex flex-wrap gap-1.5">
          {!person.workday ? (
            <Badge tone="neutral" caps={false} size="sm">{t("attendance.smena.dayOff")}</Badge>
          ) : person.lateMin > 0 ? (
            <Badge tone="warn" caps={false} size="sm">{t("attendance.smena.late", { n: person.lateMin })}</Badge>
          ) : (
            <Badge tone="success" caps={false} size="sm">{t("attendance.smena.onTime")}</Badge>
          )}
          {person.autoClosed ? <Badge tone="neutral" caps={false} size="sm">{t("attendance.smena.autoClosed")}</Badge> : null}
        </div>
      </div>
      <div className="col-start-2 flex min-w-0 flex-col gap-1 md:col-start-auto">
        <p className={cn("flex items-center gap-1.5 text-sm", person.place.where === "outside" ? "font-semibold text-danger" : "text-ink-2")}>
          <MapPin className="size-4 shrink-0" aria-hidden />
          <span className="truncate">{placeText(t, person.place)}</span>
        </p>
        <p className="truncate text-sm text-ink-2">
          <span className="text-ink-3">{t("attendance.smena.lastAction")}: </span>
          {person.lastAction ? (
            <>
              <span className="font-semibold tabular-nums text-ink">{person.lastAction.time}</span> {actionText(t, person.lastAction)}
            </>
          ) : (
            t("attendance.smena.noAction")
          )}
        </p>
      </div>
    </li>
  );
}

function AbsentRow({ person, t }: { person: ShiftAbsent; t: T }) {
  const start = person.schedule.split("–")[0];
  return (
    <li className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 py-4 md:grid-cols-[auto_minmax(0,1.2fr)_minmax(0,2.3fr)] md:items-center">
      <Avatar name={person.name} size="lg" />
      <Name id={person.id} name={person.name} job={person.job} t={t} />
      <div className="col-start-2 flex min-w-0 flex-col gap-1 md:col-start-auto">
        <p className="text-sm tabular-nums text-ink-3">{t("attendance.smena.schedule", { schedule: person.schedule })}</p>
        <p className={cn("text-sm font-semibold tabular-nums", person.overdueMin > 0 ? "text-danger" : "text-ink-2")}>
          {person.overdueMin > 0 ? t("attendance.smena.absentFor", { time: start, dur: formatDuration(person.overdueMin) }) : t("attendance.smena.absentBefore")}
        </p>
      </div>
    </li>
  );
}

function LeaveRow({ person, t }: { person: ShiftOnLeave; t: T }) {
  return (
    <li className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 py-4 md:grid-cols-[auto_minmax(0,1.2fr)_minmax(0,2.3fr)] md:items-center">
      <Avatar name={person.name} size="lg" />
      <Name id={person.id} name={person.name} job={person.job} t={t} />
      <p className="col-start-2 flex items-center gap-2 text-sm text-ink-2 md:col-start-auto">
        <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ background: person.color || "var(--color-violet)" }} />
        {t("attendance.smena.leaveUntil", { type: person.type, date: formatDate(person.to) })}
      </p>
    </li>
  );
}

type Office = ShiftBoard["offices"][number];

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="pt-2">
      <h3 className="pt-3 text-xs font-semibold uppercase tracking-wide text-ink-3">{title}</h3>
      <ul className="divide-y divide-line">{children}</ul>
    </section>
  );
}

function OfficeCard({ office, filter, t }: { office: Office; filter: Filter; t: T }) {
  const on = office.people.filter((p) => p.status === "on");
  const left = office.people.filter((p) => p.status === "left");
  const late = office.people.filter((p) => p.lateMin > 0);
  const show = (f: Filter) => filter === "all" || filter === f;
  const groups: ReactNode[] = [];
  if (filter === "late") {
    if (late.length) groups.push(<Group key="late" title={t("attendance.smena.filter.late")}>{late.map((p) => <PersonRow key={p.id} person={p} t={t} />)}</Group>);
  } else {
    if (show("on") && on.length) groups.push(<Group key="on" title={t("attendance.smena.filter.on")}>{on.map((p) => <PersonRow key={p.id} person={p} t={t} />)}</Group>);
    if (show("absent") && office.absent.length) groups.push(<Group key="absent" title={t("attendance.smena.filter.absent")}>{office.absent.map((p) => <AbsentRow key={p.id} person={p} t={t} />)}</Group>);
    if (show("leave") && office.onLeave.length) groups.push(<Group key="leave" title={t("attendance.smena.filter.leave")}>{office.onLeave.map((p) => <LeaveRow key={p.id} person={p} t={t} />)}</Group>);
    if (show("left") && left.length) groups.push(<Group key="left" title={t("attendance.smena.filter.left")}>{left.map((p) => <PersonRow key={p.id} person={p} t={t} />)}</Group>);
  }
  if (!groups.length) return null;
  const c = office.totals;
  return (
    <Card padding="lg" className="flex flex-col">
      <CardHeader title={office.name} description={t("attendance.smena.officeCount", { on: c.on, absent: c.notYet, leave: c.leave, left: c.left })} divider />
      <div className="flex flex-col">{groups}</div>
    </Card>
  );
}

function Feed({ items, t }: { items: ShiftFeedItem[]; t: T }) {
  if (!items.length) return <Card padding="lg"><EmptyState title={t("attendance.smena.feed.empty")} size="md" /></Card>;
  return (
    <Card padding="lg">
      <ol className="flex flex-col">
        {items.map((x) => (
          <li key={`${x.id}-${x.kind}-${x.at}`} className="grid grid-cols-[3.5rem_auto_minmax(0,1fr)] items-center gap-x-4 border-b border-line py-3 last:border-b-0">
            <span className="text-sm font-semibold tabular-nums text-ink">{x.time}</span>
            <Avatar name={x.name} size="sm" />
            <p className="min-w-0 truncate text-sm text-ink-2">
              <Link to={`/employees/${x.id}`} className="font-semibold text-ink hover:underline">{x.name}</Link>{" "}
              <span className={cn(x.kind === "check_in" && x.lateMin ? "font-semibold text-warn" : undefined)}>
                {x.kind === "check_in" && x.lateMin ? t("attendance.smena.feed.check_inLate", { n: x.lateMin }) : t(`attendance.smena.feed.${x.kind}`)}
              </span>
              <span className="text-ink-3"> · {x.office}</span>
            </p>
          </li>
        ))}
      </ol>
    </Card>
  );
}

export function ShiftPage() {
  const t = useT();
  const [office, setOffice] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [view, setView] = useState<View>("list");
  const { data, isLoading, isError, dataUpdatedAt } = useShift(office);
  const officeOptions = useMemo(
    () => [{ value: "", label: t("attendance.smena.allOffices") }, ...(data?.officeNames ?? []).map((name) => ({ value: name, label: name }))],
    [data?.officeNames, t],
  );
  const totals = data?.totals;
  const offices = data?.offices ?? [];
  const cards = offices
    .filter((o) => (filter === "all" ? o.people.length + o.absent.length + o.onLeave.length > 0 : count(o.totals, filter) > 0))
    .map((o) => <OfficeCard key={o.name} office={o} filter={filter} t={t} />);
  const nobody = Boolean(data) && offices.every((o) => o.people.length + o.absent.length + o.onLeave.length === 0);

  return (
    <Page>
      <PageHeader
        title={t("attendance.smena.title")}
        subtitle={t("attendance.smena.subtitle")}
        actions={
          <div className="flex flex-wrap items-center gap-4">
            {dataUpdatedAt ? <span className="text-sm text-ink-3 tabular-nums">{t("attendance.smena.updated", { time: format(dataUpdatedAt, "HH:mm:ss") })}</span> : null}
            <SegmentedControl
              size="sm"
              value={view}
              onValueChange={(v) => setView(v as View)}
              options={[
                { value: "list", label: t("attendance.smena.view.list") },
                { value: "feed", label: t("attendance.smena.view.feed") },
              ]}
              aria-label={t("attendance.smena.view.list")}
            />
            <div className="w-56">
              <Select size="sm" options={officeOptions} value={office} onValueChange={setOffice} aria-label={t("attendance.smena.allOffices")} />
            </div>
          </div>
        }
      />

      {view === "list" ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {FILTERS.map((f) => (
            <Counter key={f} filter={f} value={count(totals, f)} active={filter === f} onClick={() => setFilter(f)} loading={isLoading} t={t} />
          ))}
        </div>
      ) : null}

      {isError && !data ? (
        <Card padding="lg"><EmptyState title={t("attendance.smena.loadError")} size="md" /></Card>
      ) : view === "feed" ? (
        data ? <Feed items={data.feed ?? []} t={t} /> : null
      ) : nobody ? (
        <Card padding="lg"><EmptyState title={t("attendance.smena.empty.title")} description={t("attendance.smena.empty.description")} size="md" /></Card>
      ) : data && cards.length === 0 ? (
        <Card padding="lg"><EmptyState title={t("attendance.smena.emptyFilter")} size="md" /></Card>
      ) : (
        cards
      )}
    </Page>
  );
}
