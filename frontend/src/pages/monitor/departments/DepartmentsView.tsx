/* Departments (#departments, settings.view): which departments and AI staff the company runs (monitor.js loadOrg,
   renderOrg, orgToggle, orgApply). Switches only mark changes; they wait on the page — across views and languages —
   until "Apply and restart" sends them together (agents.manage), or Discard drops them. The server rewrites
   company.yaml, refuses a plan with a new error, and restarts the running company. License coverage and the monthly
   Claude usage are shown. Names come from the server in the page's language, so a language switch reads it again.
   agents.manage is our installer's alone (the client's owner and admins do not hold it): without it every switch is
   off-limits and a line under the lead says who switches them. */
import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { fill } from "../../../lib/i18n";
import { errorText, LoadingPanel } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import type { MonitorTexts } from "../texts";
import { DeptCard } from "./DeptCard";
import { moreTexts, type DeptTexts } from "./moreTexts";
import { afterApply, countChanges, NO_CHANGES, switchAgent, switchDept } from "./pending";
import { isOrgApplied, isOrgPage } from "./shape";
import { markConnectionsStale } from "../connections/stale";
import type { OrgAgent, OrgDept, OrgLicense, OrgPage, Pending } from "./types";

/** What the last Apply answered (its sentence, in the language it was asked in): red for a refusal, and for a change
 *  saved while something stays off for the license. Gone at the next switch, Discard or Apply. */
type Note = { text: string; bad: boolean };

export function DepartmentsView({ active, visit }: ViewProps) {
  const { t, f, lang, can, server, problem, toast } = useMonitor();
  const more = moreTexts[lang];
  const [page, setPage] = useState<OrgPage | null>(null);
  const [pending, setPending] = useState<Pending>(NO_CHANGES);
  const [note, setNote] = useState<Note | null>(null);
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set());   // the departments whose staff list is open
  const [applying, setApplying] = useState(false);
  const sending = useRef(false);                         // one Apply at a time, even before the button shows it
  const [again, setAgain] = useState(0);                 // a reading asked for after an Apply (see apply)
  const noteBox = useRef<HTMLDivElement>(null);
  // Every request that brings a page takes a number; an answer replaces the page only when its request started after
  // the one shown (an older language's answer, or a reading overtaken by an Apply, arriving late is dropped).
  const started = useRef(0);
  const shownAt = useRef(0);
  const take = useCallback((mine: number, found: OrgPage) => {
    if (mine <= shownAt.current) return false;
    shownAt.current = mine;
    setPage(found);
    return true;
  }, []);

  useEffect(() => {                                      // every visit, and a language switch while it is shown
    if (!active) return;
    const mine = ++started.current;
    const failed = (err: unknown) => {
      if (mine <= shownAt.current) return;                 // a newer answer is already shown
      if (!(err instanceof ApiError && err.status === 401)) problem("departments", err);
    };
    server.get<unknown>("/api/data/departments", lang).then((found) => {
      // A 200 the page cannot draw (shape.ts) fails like a refusal: the page shown, or the skeleton, stays.
      if (!isOrgPage(found)) failed(new Error(moreTexts[lang].orgBadAnswer));
      else if (take(mine, found)) problem("departments", null);
    }, failed);
  }, [active, visit, lang, again, server, problem, take]);

  useEffect(() => {                                      // a red note shows at the top: bring it to where the person is
    if (note?.bad) noteBox.current?.scrollIntoView?.({ block: "nearest" });
  }, [note]);

  const onDept = useCallback((d: OrgDept, on: boolean) => {
    setNote(null);
    setPending((p) => switchDept(p, d, on));
  }, []);
  const onAgent = useCallback((d: OrgDept, a: OrgAgent, on: boolean) => {
    setNote(null);
    setPending((p) => switchAgent(p, d, a, on));
  }, []);
  const onOpen = useCallback((id: string, isOpen: boolean) => {
    setOpen((old) => {
      if (old.has(id) === isOpen) return old;
      const next = new Set(old);
      if (isOpen) next.add(id);
      else next.delete(id);
      return next;
    });
  }, []);

  const discard = () => {
    setPending(NO_CHANGES);
    setNote(null);
  };

  const apply = async () => {
    if (sending.current) return;
    sending.current = true;
    const sent: Pending = { departments: { ...pending.departments }, agents: { ...pending.agents } };
    const mine = ++started.current;
    setApplying(true);
    try {
      const res = await server.post<unknown>("/api/data/departments/apply", sent, lang);
      if (!isOrgApplied(res)) {
        // A 200 that is not the server's answer (shape.ts): whether the change was made is not known. The changes
        // stay, a red note says so, and the company is read again (now, or on the next visit).
        setNote({ text: more.orgBadApply, bad: true });
        setAgain((n) => n + 1);
        return;
      }
      if (take(mine, res.page)) problem("departments", null);
      // A reading asked while the change was being made (another language, a visit) may show the company from before
      // it, or its answer may still come: read once more.
      if (started.current > mine) setAgain((n) => n + 1);
      setPending((now) => afterApply(now, sent, res.page));
      setNote({ text: res.message, bad: Boolean(res.license_off && res.license_off.length) });
      toast(res.message);
      markConnectionsStale();                               // who asks which system changed
    } catch (err) {
      setNote({ text: errorText(err), bad: true });
    } finally {
      sending.current = false;
      setApplying(false);
    }
  };

  if (!page) {
    return <div id="departments-page"><LoadingPanel /></div>;
  }
  const manage = can("agents.manage");
  const total = page.total;
  const n = countChanges(pending);
  return (
    <div id="departments-page">
      <p className="page-lead">{t.orgLead}</p>
      {!manage && <p className="note org-readonly"><Icon name="lock" className="i sm" /> {more.orgInstaller}</p>}
      <div className="sumchips org-sum">
        <b>{total.departments === 1 ? fill(more.orgTotal1, { a: total.agents })
          : fill(t.orgTotal, { d: total.departments, a: total.agents })}</b>
        {total.running < total.agents && (
          <span className="bad-text">{total.running === 1 ? fill(more.orgRunning1, { x: total.agents - 1 })
            : fill(t.orgRunning, { r: total.running, x: total.agents - total.running })}</span>
        )}
        <span className="note">{fill(t.orgCostMonth, { c: f.usd(total.cost) })}</span>
        <span className="note"><Icon name="shield" className="i sm" /> {licenseLine(t, more, page.license)}</span>
      </div>
      {note && (
        <div className={`banner ${note.bad ? "bad" : "ok"} org-note`} role={note.bad ? "alert" : undefined} ref={noteBox}>
          <Icon name={note.bad ? "alert" : "check"} />
          <div>{note.text}</div>
        </div>
      )}
      <div className="dept-grid">
        {page.departments.map((d) => (
          <DeptCard key={d.id} d={d} pending={pending} manage={manage} contact={page.contact} open={open.has(d.id)}
                    onOpen={onOpen} onDept={onDept} onAgent={onAgent} />
        ))}
      </div>
      {manage && n > 0 && (
        <div className="org-bar">
          <span>{n === 1 ? t.orgPendingN1 : fill(t.orgPendingN, { n })}</span>
          <button type="button" className="btn" id="org-discard" onClick={discard}>{t.orgDiscard}</button>
          <button type="button" className="btn primary" id="org-apply" disabled={applying} onClick={() => void apply()}>
            {applying ? t.orgApplying : t.orgApply}
          </button>
        </div>
      )}
    </div>
  );
}

/** The license in one line: none checked here, valid until a date, missing, in its grace days, ended, not usable —
 *  or, for a state this page does not know, the state as the server wrote it. */
function licenseLine(t: MonitorTexts, more: DeptTexts, license: OrgLicense | null | undefined): string {
  const lic = (license || {}) as { state?: string; valid_until?: string; stops_on?: string };
  const d = lic.valid_until || "";
  if (!lic.state) return t.orgNoLicense;
  if (lic.state === "valid") return fill(t.orgLicense, { d });
  if (lic.state === "missing") return t.orgLicenseMissing;
  if (lic.state === "grace") return fill(more.orgLicenseGrace, { d, stop: lic.stops_on || "" });
  if (lic.state === "ended") return fill(more.orgLicenseEnded, { d });
  if (lic.state === "invalid") return more.orgLicenseInvalid;
  return fill(t.orgLicenseOther, { s: lic.state, d });
}
