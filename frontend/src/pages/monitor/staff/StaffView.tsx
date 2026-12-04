/* Staff (#staff, staff.view; agentco/apps/pages/services/staff.py through views/staff.py): the company's own staff list
   — who works here, at which branch and in which department, and the one Telegram account bound to each — with the
   counts per branch and department at the top, filters (branch, department, working or left, Telegram bound or not)
   and a search, and below it the company's branches with their position on the map and radius. Those who may change
   it (staff.manage) add and edit people, mark them as left (nobody is deleted), import an Excel or CSV list, make the
   one-time link that binds a person's Telegram account (shown once), unbind it, and add, edit or remove branches.
   It loads each time it is opened and when the language changes while it is open (department names come from the
   server in ?lang=); every change answers with the whole page again, taken as Bot users takes its own
   (botusers/logic.ts Loads). The filters stay while the page lives. */
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { fill, type Lang } from "../../../lib/i18n";
import { errorText, LoadingPanel, PersonAvatar } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import { Loads } from "../botusers/logic";
import {
  BranchDialog, EmployeeDialog, ImportDialog, LeaveDialog, LinkDialog, RemoveBranchDialog, UnbindDialog,
} from "./dialogs";
import {
  dayOf, hoursLine, hoursText, mapLink, NO_FILTERS, NONE, positionText, shortDay, shown, tally, type StFilters,
} from "./logic";
import { staffTexts } from "./moreTexts";
import type { ImportDone, StBranch, StDone, StEmployee, StSend, StaffPage } from "./types";

export function StaffView({ active, visit }: ViewProps) {
  const { lang, meta, server, toast, problem, openModal, can, now: clock } = useMonitor();
  const s = staffTexts[lang];
  const [page, setPage] = useState<StaffPage | null>(null);
  const [filters, setFilters] = useState<StFilters>(NO_FILTERS);
  const [busy, setBusy] = useState<ReadonlySet<number>>(new Set());   // rows whose invite or "working again" is on its way
  const loads = useRef(new Loads());
  const now = useRef({ lang, active });
  useLayoutEffect(() => {
    now.current = { lang, active };
  });

  const load = useCallback((language: Lang) => {
    const mine = loads.current.start();
    server.get<StaffPage>("/api/staff", language).then((found) => {
      const { newest, fresh } = loads.current.answer(mine);
      if (!newest) return;
      if (fresh) setPage(found);
      problem("staff", null);
    }, (err) => {
      if (!loads.current.answer(mine).newest) return;
      if (!(err instanceof ApiError && err.status === 401)) problem("staff", err);
    });
  }, [server, problem]);

  useEffect(() => {
    if (active) load(lang);
  }, [active, visit, lang, load]);

  /** A change, in the page's language; its answer is the page after it (and the server's sentence). */
  const send: StSend = useCallback(async (path: string, body: object) => {
    const sent = loads.current.send();
    const language = now.current.lang;
    const res = await server.post<StDone>(path, body, language);
    const coming = loads.current.changed(sent);
    setPage(res.page);
    toast(res.message);
    if (language !== now.current.lang && now.current.active && !coming) load(now.current.lang);
    return res;
  }, [server, toast, load]);

  /** An import's answer: the page after it. */
  const took = useCallback((done: ImportDone) => {
    loads.current.changed(loads.current.send());
    setPage(done.page);
    toast(done.message);
  }, [toast]);

  if (!page) {
    return <div id="staff-page"><LoadingPanel /></div>;
  }

  const manage = can("staff.manage");
  const timezone = meta?.timezone || "Asia/Tashkent";
  const today = page.today || dayOf(new Date(clock()).toISOString(), timezone);
  const set = (patch: Partial<StFilters>) => setFilters((old) => ({ ...old, ...patch }));
  const working = (id: number, work: Promise<unknown>) => {
    setBusy((old) => new Set(old).add(id));
    work.catch((err) => toast(errorText(err))).finally(() => setBusy((old) => {
      const next = new Set(old);
      next.delete(id);
      return next;
    }));
  };
  const invite = (e: StEmployee) => working(e.id, send("/api/staff/invite", { id: e.id }).then((res) => {
    if (res.link) openModal(<LinkDialog person={e} link={res.link} days={res.days ?? page.invite_days} />, { wide: true });
  }));
  const back = (e: StEmployee) => working(e.id, send("/api/staff/back", { id: e.id }));
  const edit = (e: StEmployee | null) => openModal(<EmployeeDialog person={e} page={page} send={send} today={today} />,
    { wide: true });
  const branchDialog = (b: StBranch | null) => openModal(<BranchDialog branch={b} send={send} />);

  const actions = (e: StEmployee): ReactNode => {
    if (!manage) return null;
    const wait = busy.has(e.id);
    if (e.status === "left") {
      return (
        <>
          <button type="button" className="btn small" data-st="edit" onClick={() => edit(e)}>{s.stEdit}</button>
          <button type="button" className="btn small" data-st="back" disabled={wait} onClick={() => back(e)}>{s.stBack}</button>
        </>
      );
    }
    return (
      <>
        <button type="button" className="btn small" data-st="edit" onClick={() => edit(e)}>{s.stEdit}</button>
        {e.bound ? (
          <button type="button" className="btn small" data-st="unbind"
                  onClick={() => openModal(<UnbindDialog person={e} send={send} />)}>{s.stUnbind}</button>
        ) : (
          <button type="button" className="btn small primary" data-st="invite" disabled={wait} onClick={() => invite(e)}>
            <Icon name="telegram" className="i sm" />{e.invited ? s.stInviteAgain : s.stInvite}
          </button>
        )}
        <button type="button" className="btn small danger" data-st="leave"
                onClick={() => openModal(<LeaveDialog person={e} today={today} send={send} />)}>{s.stLeave}</button>
      </>
    );
  };

  const rows = shown(page, filters);
  const filtered = filters.q.trim() || filters.branch || filters.department || filters.telegram !== "all" || filters.status !== "active";
  const byBranch = tally(page.counts.branches, page.branches);
  const byDept = tally(page.counts.departments, page.departments);
  const working1 = page.counts.active === 1 ? s.stCountWorking1 : fill(s.stCountWorking, { n: page.counts.active });

  let list: ReactNode;
  if (rows.length) {
    list = (
      <div className="panel bu-list" id="st-list">
        {rows.map((e) => <Row key={e.id} e={e} actions={actions(e)} roles={page.roles} today={today} />)}
      </div>
    );
  } else if (page.employees.length && filtered) {
    list = <div className="empty"><p>{s.stNoMatch}</p></div>;
  } else {
    list = (
      <div className="empty">
        <div className="art"><Icon name="user" /></div>
        <p>{page.employees.length ? s.stNoMatch : s.stEmpty}</p>
      </div>
    );
  }

  return (
    <div id="staff-page">
      <p className="page-lead">{s.stLead}</p>
      {page.agents === "demo" && (
        <div className="hint-box st-demo">
          <Icon name="alert" className="i sm" />
          <span>{s.stDemo}{" "}{can("settings.view") && <a href="#connections">{s.stOpenConnections}</a>}</span>
        </div>
      )}
      <div className="sumchips st-sum">
        <b>{working1}</b>
        <span className="chip ok">{fill(s.stCountBound, { n: page.counts.bound })}</span>
        {page.counts.left > 0 && <span className="chip">{fill(s.stCountLeft, { n: page.counts.left })}</span>}
      </div>
      {(byBranch.length > 0 || byDept.length > 0) && (
        <div className="st-tally">
          {byBranch.length > 0 && (
            <div className="chips" role="group" aria-label={s.stByBranch}>
              <span className="st-tally-label">{s.stByBranch}</span>
              {byBranch.map((x) => {
                const id = x.id || NONE;
                const on = filters.branch === id;
                return (
                  <button type="button" key={id} className={on ? "chip ok" : "chip"} data-branch={id} aria-pressed={on}
                          onClick={() => set({ branch: on ? "" : id, status: "active" })}>
                    {(x.name || s.stNoBranch) + " · " + x.n}
                  </button>
                );
              })}
            </div>
          )}
          {byDept.length > 0 && (
            <div className="chips" role="group" aria-label={s.stByDept}>
              <span className="st-tally-label">{s.stByDept}</span>
              {byDept.map((x) => {
                const id = x.id || NONE;
                const on = filters.department === id;
                return (
                  <button type="button" key={id} className={on ? "chip ok" : "chip"} data-dept={id} aria-pressed={on}
                          onClick={() => set({ department: on ? "" : id, status: "active" })}>
                    {(x.name || s.stNoDept) + " · " + x.n}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}
      <div className="toolbar st-toolbar">
        <label className="field">
          <span className="sr">{s.stSearch}</span>
          <Icon name="search" />
          <input id="st-q" type="search" autoComplete="off" spellCheck={false} placeholder={s.stSearch} value={filters.q}
                 onChange={(e) => set({ q: e.target.value })} />
        </label>
        <select className="input st-select" id="st-f-branch" aria-label={s.stFilterBranch} value={filters.branch}
                onChange={(e) => set({ branch: e.target.value })}>
          <option value="">{s.stAllBranches}</option>
          {page.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          <option value={NONE}>{s.stNoBranch}</option>
        </select>
        <select className="input st-select" id="st-f-dept" aria-label={s.stFilterDept} value={filters.department}
                onChange={(e) => set({ department: e.target.value })}>
          <option value="">{s.stAllDepts}</option>
          {page.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          <option value={NONE}>{s.stNoDept}</option>
        </select>
        <select className="input st-select" id="st-f-status" aria-label={s.stFilterStatus} value={filters.status}
                onChange={(e) => set({ status: e.target.value as StFilters["status"] })}>
          <option value="active">{s.stWorking}</option>
          <option value="left">{s.stLeftTab}</option>
          <option value="all">{s.stAll}</option>
        </select>
        <select className="input st-select" id="st-f-telegram" aria-label={s.stFilterBound} value={filters.telegram}
                onChange={(e) => set({ telegram: e.target.value as StFilters["telegram"] })}>
          <option value="all">{s.stAnyTelegram}</option>
          <option value="bound">{s.stBoundOnly}</option>
          <option value="unbound">{s.stUnboundOnly}</option>
        </select>
        {manage && (
          <div className="st-buttons">
            <button type="button" className="btn small" data-st="import"
                    onClick={() => openModal(<ImportDialog took={took} />, { wide: true })}>
              <Icon name="upload" className="i sm" />{s.stImport}
            </button>
            <button type="button" className="btn small primary" data-st="add" onClick={() => edit(null)}>
              <Icon name="adduser" className="i sm" />{s.stAdd}
            </button>
          </div>
        )}
      </div>
      {list}

      <div className="section-title" id="st-branches-title">{s.stBranches}</div>
      <p className="page-lead">{s.stBranchesLead}</p>
      {manage && (
        <div className="st-buttons st-branch-add">
          <button type="button" className="btn small" data-st="add-branch" onClick={() => branchDialog(null)}>
            <Icon name="globe" className="i sm" />{s.stAddBranch}
          </button>
        </div>
      )}
      {page.branches.length > 0 && (
        <div className="panel bu-list" id="st-branches">
          {page.branches.map((b) => (
            <BranchRow key={b.id} b={b} actions={manage ? (
              <>
                <button type="button" className="btn small" data-st="edit-branch" onClick={() => branchDialog(b)}>{s.stEdit}</button>
                {b.source === "branches" && b.listed === 0 && (
                  <button type="button" className="btn small danger" data-st="remove-branch"
                          onClick={() => openModal(<RemoveBranchDialog branch={b} send={send} />)}>{s.stRemove}</button>
                )}
              </>
            ) : null} />
          ))}
        </div>
      )}
    </div>
  );
}

/** One person: initials, name and position, chips (left, branch, department, roles, Telegram, a change of hours ahead),
 *  phone, start and hours. */
function Row({ e, actions, roles, today }: { e: StEmployee; actions: ReactNode; roles: StaffPage["roles"]; today: string }) {
  const { lang, meta } = useMonitor();
  const s = staffTexts[lang];
  const timezone = meta?.timezone || "Asia/Tashkent";
  let telegram: ReactNode = null;
  if (e.status === "active") {
    if (e.bound) {
      telegram = <span className="chip ok" data-tg="bound">{e.telegram_name ? fill(s.stBound, { name: e.telegram_name }) : s.stBoundNoName}</span>;
    } else if (e.invited) {
      telegram = <span className="chip appr" data-tg="invited">{fill(s.stInvited, { d: dayOf(e.invite_expires, timezone) })}</span>;
    } else {
      telegram = <span className="chip" data-tg="none">{s.stNotBound}</span>;
    }
  }
  const meta2 = [e.phone ?? "", e.start_date ? fill(s.stSince, { d: e.start_date }) : "",
    hoursText(e.schedule, s.stDays, s.stHours, s.stOff, s.stHoursNight)].filter(Boolean).join(" · ");
  return (
    <article className="bu-row" data-staff-id={e.id}>
      <PersonAvatar person={{ name: e.full_name }} />
      <div className="bu-main">
        <div className="bu-name"><b>{e.full_name}</b>{e.position ? <small>{e.position}</small> : null}</div>
        <div className="chips bu-chips">
          {e.status === "left" && (
            <span className="chip off">{e.end_date ? fill(s.stLeftChip, { d: e.end_date }) : s.stLeftChipNoDate}</span>
          )}
          {e.branch && <span className="chip" data-chip="branch">{e.branch_name || e.branch}</span>}
          {e.department && <span className="chip" data-chip="dept">{e.department_name || e.department}</span>}
          {(e.roles ?? []).map((id) => (
            <span className="chip ok" data-chip="role" key={id}>{roles?.find((r) => r.id === id)?.name ?? id}</span>
          ))}
          {telegram}
          {e.status === "active" && e.hours_next?.[0] && (
            <span className="chip appr" data-chip="hours-next">
              {fill(s.stHoursNext, { d: shortDay(e.hours_next[0].from, today),
                hours: hoursLine(e.hours_next[0].schedule, s.stDays, s.stHours, s.stOff, s.stHoursNight, s.stCompanyHours) })}
            </span>
          )}
        </div>
        {meta2 ? <small className="bu-meta">{meta2}</small> : null}
        {e.notes ? <small className="bu-meta">{e.notes}</small> : null}
      </div>
      <div className="row-actions">{actions}</div>
    </article>
  );
}

/** One branch: its name, address, position and radius (with a link to the map), people working there, and chips. */
function BranchRow({ b, actions }: { b: StBranch; actions: ReactNode }) {
  const { lang } = useMonitor();
  const s = staffTexts[lang];
  const where = positionText(b);
  return (
    <article className="bu-row" data-branch-id={b.id}>
      <span className="av st-pin"><Icon name="globe" /></span>
      <div className="bu-main">
        <div className="bu-name"><b>{b.name}</b>{b.address ? <small>{b.address}</small> : null}</div>
        <div className="chips bu-chips">
          {!b.active && <span className="chip off">{s.stInactive}</span>}
          {where ? (
            <span className="chip" data-chip="position">{where + " · " + fill(s.stRadius, { m: b.radius_m })}</span>
          ) : (
            <span className="chip appr" data-chip="position">{s.stNoPosition}</span>
          )}
          <span className="chip">{b.employees === 1 ? s.stPeopleAt1 : fill(s.stPeopleAt, { n: b.employees })}</span>
          {b.source === "locations" && <span className="chip">{s.stFromLocations}</span>}
        </div>
        {where && (
          <small className="bu-meta">
            <a href={mapLink(b)} target="_blank" rel="noopener noreferrer">{s.stMap}<Icon name="external" className="i sm" /></a>
          </small>
        )}
      </div>
      <div className="row-actions">{actions}</div>
    </article>
  );
}
