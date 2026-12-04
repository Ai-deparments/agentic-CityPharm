// Who sees what is the server's answer to /me: an employee gets their day, month, tasks, leave and requests; HR gets the
// board and the corrections to decide (and their own tasks, leave and day under "Men"). The HR routes are only a view: every HR call is checked
// again on the server (an employee gets 403).
import { useState } from "react";
import { Navigate, Route, Routes, useLocation, useParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { CalendarDays, ClipboardList, Clock, LayoutList, ListChecks, Lock, TreePalm, UserRound, UserX } from "lucide-react";
import { api, ApiError, keys } from "@/api/client";
import type { Day, Me } from "@/api/types";
import { Screen } from "@/components/Screen";
import { TabBar, type TabItem } from "@/components/TabBar";
import { Button, Skeleton } from "@/components/ui";
import { t } from "@/i18n";
import { CorrectionSheet } from "@/screens/CorrectionSheet";
import { MonthView } from "@/screens/MonthView";
import { RequestsView } from "@/screens/RequestsView";
import { TodayView } from "@/screens/TodayView";
import { Board } from "@/screens/hr/Board";
import { HrRequests, useHrLeave } from "@/screens/hr/HrRequests";
import { LeaveView } from "@/screens/LeaveView";
import { TasksView, useMyTasks } from "@/screens/TasksView";

export function App() {
  const me = useQuery({ queryKey: keys.me, queryFn: api.me, retry: (n, e) => !(e instanceof ApiError && (e.status === 401 || e.status === 403)) && n < 1 });

  if (me.isPending) {
    return (
      <Screen title=" ">
        <Skeleton className="h-40 w-full rounded-card" />
      </Screen>
    );
  }
  if (me.isError) {
    const e = me.error instanceof ApiError ? me.error : null;
    if (e?.status === 401) return <Blocked icon={<Lock size={28} aria-hidden />} title={t("error.auth.title")} body={t("error.auth.body")} />;
    if (e?.status === 403) return <Blocked icon={<UserX size={28} aria-hidden />} title={t("error.unlinked.title")} body={e.message && e.code !== "forbidden" ? e.message : t("error.unlinked.body")} />;
    return <Blocked icon={<Lock size={28} aria-hidden />} title={t("error.server.title")} body={t("error.server.body")} retry={() => void me.refetch()} />;
  }
  return me.data.role === "hr" ? <HrApp me={me.data} /> : <EmployeeApp me={me.data} />;
}

const companyMonth = (me: Me) => companyDay(me).slice(0, 7);
/** The company's today (yyyy-MM-dd) from the server's instant, in the company's timezone. */
function companyDay(me: Me): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: me.timezone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(me.now));
  } catch {
    return me.now.slice(0, 10);
  }
}

function Blocked({ icon, title, body, retry }: { icon: React.ReactNode; title: string; body: string; retry?: () => void }) {
  return (
    <Screen>
      <div className="animate-fade flex flex-1 flex-col items-center justify-center px-6 py-20 text-center">
        <div className="grid size-16 place-items-center rounded-full bg-neutral-soft text-ink-2">{icon}</div>
        <h1 className="mt-4 text-lg font-bold">{title}</h1>
        <p className="mt-1 max-w-[300px] text-ink-2">{body}</p>
        {retry && <div className="mt-5 w-full max-w-[240px]"><Button variant="secondary" onClick={retry}>{t("common.retry")}</Button></div>}
      </div>
    </Screen>
  );
}

function Who({ me }: { me: Me }) {
  return (
    <span className="max-w-[55%] shrink-0 truncate rounded-full bg-surface px-3 py-1 text-[13px] font-semibold shadow-card">
      {me.employee.name}
    </span>
  );
}

/** Oyim with the correction sheet on a tapped day. */
function MyMonth({ me }: { me: Me }) {
  const [day, setDay] = useState<Day | null>(null);
  const today = companyDay(me);
  return (
    <>
      <MonthView current={companyMonth(me)} load={(m) => api.month(m)} queryKey={keys.month} onDay={setDay} />
      {day && (
        <CorrectionSheet
          date={day.date}
          maxDate={today}
          kind={day.in && !day.out ? "FORGOT_OUT" : !day.in ? "FORGOT_IN" : "OTHER"}
          onClose={() => setDay(null)}
        />
      )}
    </>
  );
}

// ------------------------------------------------------------------ employee
function EmployeeApp({ me }: { me: Me }) {
  const open = useMyTasks().data?.open.length ?? 0;
  const tabs: TabItem[] = [
    { to: "/bugun", label: t("tab.today"), Icon: Clock },
    { to: "/oy", label: t("tab.month"), Icon: CalendarDays },
    { to: "/vazifalar", label: t("tab.tasks"), Icon: ListChecks, badge: open || undefined },
    { to: "/tatil", label: t("tab.leave"), Icon: TreePalm },
    { to: "/sorovlar", label: t("tab.requests"), Icon: ClipboardList },
  ];
  const bar = <TabBar tabs={tabs} />;
  return (
    <Routes>
      <Route path="/bugun" element={<Screen title={t("today.title")} aside={<Who me={me} />} tabs={bar}><TodayView /></Screen>} />
      <Route path="/oy" element={<Screen title={t("month.title")} tabs={bar}><MyMonth me={me} /></Screen>} />
      <Route path="/vazifalar" element={<Screen title={t("tasks.title")} tabs={bar}><TasksView /></Screen>} />
      <Route path="/tatil" element={<Screen title={t("leave.title")} tabs={bar}><LeaveView /></Screen>} />
      <Route path="/sorovlar" element={<Screen title={t("req.title")} tabs={bar}><RequestsView today={companyDay(me)} /></Screen>} />
      <Route path="*" element={<Navigate to="/bugun" replace />} />
    </Routes>
  );
}

// ------------------------------------------------------------------ HR
function HrApp({ me }: { me: Me }) {
  const board = useQuery({ queryKey: keys.board, queryFn: api.board, refetchInterval: 60_000 });
  const leave = useHrLeave();
  const waiting = (board.data?.pendingCorrections ?? 0) + (leave.data?.items.length ?? 0);
  const open = useMyTasks().data?.open.length ?? 0;
  const tabs: TabItem[] = [
    { to: "/hr", label: t("tab.today"), Icon: LayoutList, end: true },
    { to: "/hr/sorovlar", label: t("tab.requests"), Icon: ClipboardList, badge: waiting || undefined },
    { to: "/vazifalar", label: t("tab.tasks"), Icon: ListChecks, badge: open || undefined },
    { to: "/tatil", label: t("tab.leave"), Icon: TreePalm },
    { to: "/men", label: t("tab.me"), Icon: UserRound },
  ];
  const bar = <TabBar tabs={tabs} />;
  return (
    <Routes>
      <Route path="/hr" element={<Screen title={t("hr.title")} aside={<Who me={me} />} tabs={bar}><Board me={me} /></Screen>} />
      <Route path="/hr/xodim/:id" element={<Person me={me} />} />
      <Route path="/hr/sorovlar" element={<Screen title={t("hrreq.title")} tabs={bar}><HrRequests /></Screen>} />
      <Route path="/vazifalar" element={<Screen title={t("tasks.title")} tabs={bar}><TasksView /></Screen>} />
      <Route path="/tatil" element={<Screen title={t("leave.title")} tabs={bar}><LeaveView /></Screen>} />
      <Route path="/men" element={<Screen title={t("me.title")} tabs={bar}><Mine me={me} /></Screen>} />
      <Route path="*" element={<Navigate to="/hr" replace />} />
    </Routes>
  );
}

function Mine({ me }: { me: Me }) {
  return (
    <>
      <TodayView />
      <div className="mt-6"><MyMonth me={me} /></div>
    </>
  );
}

function Person({ me }: { me: Me }) {
  const { id } = useParams();
  const location = useLocation();
  const employee = Number(id);
  const name = (location.state as { name?: string } | null)?.name;
  return (
    <Screen title={name ?? t("hr.person")} back>
      <MonthView current={companyMonth(me)} load={(m) => api.hrMonth(employee, m)} queryKey={(m) => keys.hrMonth(employee, m)} />
    </Screen>
  );
}
