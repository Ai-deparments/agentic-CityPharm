/* The Staff view's dialogs: add or edit a person (with their own working hours — from a day, today by default: the days
   before keep theirs; a change ahead shows as upcoming and can be cancelled, earlier hours are listed — and the bot's
   language), the
   one-time Telegram link (shown once, with Copy), unbind a Telegram account, mark someone as left, add or edit a branch
   (its position typed or pasted as a maps link, its radius), remove a branch nobody names, and import a file (its
   columns guessed by the server, changed here, and what importing would do shown before anything is done). Each change
   goes through the view (`send`: the page's language, the server's answer taken as the page); a refusal shows in the
   dialog's red box. A dialog closed before its answer came no longer closes whatever dialog is open by then. */
import { useRef, useState, type ChangeEvent, type ReactNode, type SelectHTMLAttributes } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import { ConfirmDialog, DialogForm, InputRow, ModalError, upTop, useOpen } from "../Modal";
import {
  addDays, chosen, DAYS, hoursLine, hoursOf, hoursWhen, importPath, isNight, positionText, scheduleBody, shortDay,
  type Hours,
} from "./logic";
import { staffTexts } from "./moreTexts";
import {
  BOT_LANGUAGES, IMPORT_FIELDS, type Columns, type ImportDone, type ImportPreview, type StBranch, type StEmployee,
  type StHoursNext, type StSchedule, type StSend, type StaffPage,
} from "./types";

/** A labelled select of a dialog, like InputRow. */
export function SelectRow({ id, label, children, ...select }: { id: string; label: string; children: ReactNode }
  & SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <label className="field-row" htmlFor={id}>
      <span>{label}</span>
      <select className="input" id={id} {...select}>{children}</select>
    </label>
  );
}

const value = (form: HTMLFormElement, id: string): string =>
  ((form.querySelector(`#${id}`) as HTMLInputElement | HTMLSelectElement | null)?.value ?? "").trim();

/* ------------------------------------------------------------------ a person */

export function EmployeeDialog({ person, page, send, today }: { person: StEmployee | null; page: StaffPage; send: StSend;
  today: string }) {
  const { lang, closeModal } = useMonitor();
  const s = staffTexts[lang];
  const open = useOpen();
  const day = page.today || today;                       // the company's today: what "from today" means
  const [hours, setHours] = useState<Hours>(() => hoursOf(person?.schedule));
  const [from, setFrom] = useState(day);
  const [upcoming, setUpcoming] = useState<StHoursNext[]>(() => [...(person?.hours_next ?? [])]);
  const [cancelFailed, setCancelFailed] = useState<string | null>(null);
  const [roles, setRoles] = useState<string[]>(() => [...(person?.roles ?? [])]);
  const { can } = useMonitor();
  const toggleDay = (d: string) => setHours((h) => ({ ...h, off: h.off.includes(d) ? h.off.filter((x) => x !== d) : [...h.off, d] }));
  const line = (h: StSchedule | null) => hoursLine(h, s.stDays, s.stHours, s.stOff, s.stHoursNight, s.stCompanyHours);
  const when = hoursWhen(from, day);
  /** A change ahead, taken back: the list here follows the server's answer. */
  const cancel = async (change: string) => {
    if (!person) return;
    setCancelFailed(null);
    try {
      const res = await send("/api/staff/hours_cancel", { id: person.id, from: change });
      if (open.current) setUpcoming(res.employee?.hours_next ?? []);
    } catch (err) {
      if (open.current) setCancelFailed(errorText(err));
    }
  };
  const submit = async (form: HTMLFormElement) => {
    const body: Record<string, unknown> = {
      full_name: value(form, "st-name"), position: value(form, "st-position"), department: value(form, "st-dept"),
      branch: value(form, "st-branch"), phone: value(form, "st-phone"), start_date: value(form, "st-start"),
      notes: value(form, "st-notes"), schedule: scheduleBody(hours), language: value(form, "st-lang"),
    };
    if (page.roles?.length) body.roles = page.roles.filter((r) => roles.includes(r.id)).map((r) => r.id);
    if (person) {
      body.id = person.id;
      body.hours_from = from || day;                     // the hours from that day; the days before keep theirs
    }
    try {
      await send(person ? "/api/staff/change" : "/api/staff/add", body);
      if (open.current) closeModal();
    } catch (err) {
      upTop(form);
      throw err;
    }
  };
  const branches = page.branches.filter((b) => b.active || b.id === person?.branch);
  return (
    <>
      <h3>{person ? fill(s.stEditTitle, { name: person.full_name }) : s.stAddTitle}</h3>
      <DialogForm go={person ? s.stDone : s.stAdd} onSubmit={submit} className="st-form">
        <InputRow id="st-name" label={s.stName} defaultValue={person?.full_name ?? ""} required maxLength={200} autoComplete="off" />
        <InputRow id="st-position" label={s.stPosition} defaultValue={person?.position ?? ""} maxLength={100} autoComplete="off" />
        <div className="st-pair">
          <SelectRow id="st-branch" label={s.stBranch} defaultValue={person?.branch ?? ""}>
            <option value="">{s.stNone}</option>
            {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </SelectRow>
          <SelectRow id="st-dept" label={s.stDept} defaultValue={person?.department ?? ""}>
            <option value="">{s.stNone}</option>
            {page.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            {person?.department && !page.departments.some((d) => d.id === person.department) && (
              <option value={person.department}>{person.department_name || person.department}</option>
            )}
          </SelectRow>
        </div>
        <div className="st-pair">
          <InputRow id="st-phone" label={s.stPhone} defaultValue={person?.phone ?? ""} inputMode="tel" autoComplete="off" />
          <InputRow id="st-start" label={s.stStart} type="date" defaultValue={person?.start_date ?? ""} />
        </div>
        <small className="hint">{s.stPhoneHint}</small>
        <fieldset className="bu-set">
          <legend>{s.stHoursTitle}</legend>
          <div className="st-pair">
            <InputRow id="st-from" label={s.stFrom} type="time" value={hours.start}
                      onChange={(e) => setHours((h) => ({ ...h, start: e.target.value }))} />
            <InputRow id="st-to" label={s.stTo} type="time" value={hours.end}
                      onChange={(e) => setHours((h) => ({ ...h, end: e.target.value }))} />
          </div>
          {isNight(hours.start, hours.end) && <small className="hint" data-hint="night">{s.stNight}</small>}
          <div className="st-days" role="group" aria-label={s.stDaysOff}>
            <span>{s.stDaysOff}</span>
            {DAYS.map((d) => (
              <label className="bu-check" key={d}>
                <input type="checkbox" data-day={d} checked={hours.off.includes(d)} onChange={() => toggleDay(d)} />
                <span>{s.stDays[d]}</span>
              </label>
            ))}
          </div>
          {person && (
            <>
              <InputRow id="st-hours-from" label={s.stHoursFrom} type="date" value={from} required
                        min={addDays(day, -(page.hours_back_days ?? 62))} max={addDays(day, page.hours_ahead_days ?? 366)}
                        onChange={(e) => setFrom(e.target.value)} />
              {when === "past" ? (
                <div className="hint-box" data-hint="recount">
                  <Icon name="alert" className="i sm" />
                  <span>{fill(s.stHoursRecount, { d: shortDay(from, day) })}</span>
                </div>
              ) : (
                <small className="hint" data-hint={when}>{when === "ahead" ? s.stHoursAhead : s.stHoursFromHint}</small>
              )}
              {upcoming.length > 0 && (
                <div className="st-hours" data-hours="next">
                  <span>{s.stHoursUpcoming}</span>
                  <ul>
                    {upcoming.map((c) => (
                      <li key={c.from}>
                        <span>{fill(s.stHoursNext, { d: shortDay(c.from, day), hours: line(c.schedule) })}</span>
                        <button type="button" className="btn small" data-cancel={c.from} onClick={() => void cancel(c.from)}>
                          {s.stHoursCancel}
                        </button>
                      </li>
                    ))}
                  </ul>
                  <ModalError text={cancelFailed} />
                </div>
              )}
              {(person.hours_before ?? []).length > 0 && (
                <div className="st-hours" data-hours="before">
                  <span>{s.stHoursEarlier}</span>
                  <ul>
                    {(person.hours_before ?? []).map((h) => (
                      <li key={`${h.from ?? ""}:${h.until ?? ""}`}>
                        {h.from
                          ? fill(s.stHoursSpan, { from: shortDay(h.from, day), until: shortDay(h.until, day), hours: line(h.schedule) })
                          : fill(s.stHoursUntil, { d: shortDay(h.until, day), hours: line(h.schedule) })}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </fieldset>
        <SelectRow id="st-lang" label={s.stLang} defaultValue={person?.language ?? ""}>
          <option value="">{s.stLangCompany}</option>
          {BOT_LANGUAGES.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
        </SelectRow>
        <small className="hint">{s.stLangHint}</small>
        <fieldset className="bu-set" id="st-roles">
          <legend>{s.stRolesTitle}</legend>
          {page.roles?.length ? (
            <>
              <small className="hint">{s.stRolesHint}</small>
              <div className="bu-agents">
                {page.roles.map((r) => (
                  <label className="bu-check" key={r.id}>
                    <input type="checkbox" data-role={r.id} checked={roles.includes(r.id)}
                           onChange={(e) => {
                             const ticked = e.currentTarget.checked;
                             setRoles((old) => (ticked ? [...old.filter((x) => x !== r.id), r.id] : old.filter((x) => x !== r.id)));
                           }} />
                    <span>{r.name}</span>
                  </label>
                ))}
              </div>
            </>
          ) : (
            <small className="hint">
              {s.stNoRoles}{" "}{can("people.manage") && <a href="#roles" onClick={closeModal}>{s.stOpenRoles}</a>}
            </small>
          )}
        </fieldset>
        <InputRow id="st-notes" label={s.stNotes} defaultValue={person?.notes ?? ""} maxLength={1000} autoComplete="off" />
        <small className="hint">{s.stNotesHint}</small>
      </DialogForm>
    </>
  );
}

/** The one-time link, just made: shown now and never again. */
export function LinkDialog({ person, link, days }: { person: StEmployee; link: string; days: number }) {
  const { lang, toast, closeModal } = useMonitor();
  const s = staffTexts[lang];
  const box = useRef<HTMLInputElement>(null);
  const copy = async () => {
    box.current?.select();
    try {
      await navigator.clipboard.writeText(link);
      toast(s.stCopied);
    } catch {
      /* the link is selected: the person copies it themselves */
    }
  };
  return (
    <>
      <h3>{fill(s.stInviteTitle, { name: person.full_name })}</h3>
      <p className="lead">{fill(s.stInviteLead, { days })}</p>
      <div className="st-link">
        <input className="input" id="st-link" readOnly value={link} ref={box} onFocus={(e) => e.currentTarget.select()} />
        <button type="button" className="btn" onClick={() => void copy()}><Icon name="link" className="i sm" />{s.stCopy}</button>
      </div>
      <div className="actions">
        <button type="button" className="btn primary" onClick={closeModal}>{s.stDone}</button>
      </div>
    </>
  );
}

export function UnbindDialog({ person, send }: { person: StEmployee; send: StSend }) {
  const { lang, closeModal } = useMonitor();
  const s = staffTexts[lang];
  const open = useOpen();
  return (
    <ConfirmDialog title={fill(s.stUnbindTitle, { name: person.full_name })} lead={s.stUnbindLead} go={s.stUnbind} tone="danger"
      action={async () => {
        await send("/api/staff/unbind", { id: person.id });
        if (open.current) closeModal();
      }} />
  );
}

export function LeaveDialog({ person, today, send }: { person: StEmployee; today: string; send: StSend }) {
  const { lang, closeModal } = useMonitor();
  const s = staffTexts[lang];
  const open = useOpen();
  return (
    <>
      <h3>{fill(s.stLeaveTitle, { name: person.full_name })}</h3>
      <p className="lead">{s.stLeaveLead}</p>
      <DialogForm go={s.stLeave} tone="danger" onSubmit={async (form) => {
        await send("/api/staff/leave", { id: person.id, end_date: value(form, "st-end") });
        if (open.current) closeModal();
      }}>
        <InputRow id="st-end" label={s.stLeaveDate} type="date" defaultValue={today} required />
      </DialogForm>
    </>
  );
}

/* ------------------------------------------------------------------ a branch */

export function BranchDialog({ branch, send }: { branch: StBranch | null; send: StSend }) {
  const { lang, closeModal } = useMonitor();
  const s = staffTexts[lang];
  const open = useOpen();
  const submit = async (form: HTMLFormElement) => {
    const body: Record<string, unknown> = {
      name: value(form, "br-name"), address: value(form, "br-address"), position: value(form, "br-position"),
      radius_m: value(form, "br-radius"), active: (form.querySelector("#br-active") as HTMLInputElement).checked,
    };
    if (branch) body.id = branch.id;
    try {
      await send(branch ? "/api/staff/branches/change" : "/api/staff/branches/add", body);
      if (open.current) closeModal();
    } catch (err) {
      upTop(form);
      throw err;
    }
  };
  return (
    <>
      <h3>{branch ? fill(s.stBranchTitle, { name: branch.name }) : s.stBranchAddTitle}</h3>
      <DialogForm go={branch ? s.stDone : s.stAddBranch} onSubmit={submit}>
        <InputRow id="br-name" label={s.stBranchName} defaultValue={branch?.name ?? ""} required maxLength={100} autoComplete="off" />
        <InputRow id="br-address" label={s.stAddress} defaultValue={branch?.address ?? ""} maxLength={200} autoComplete="off" />
        <InputRow id="br-position" label={s.stPosition2} defaultValue={branch ? positionText(branch) : ""} autoComplete="off"
                  placeholder="41.2995, 69.2401" />
        <small className="hint">{s.stPositionHint}</small>
        <InputRow id="br-radius" label={s.stRadiusLabel} type="number" min={10} max={1000} step={1}
                  defaultValue={String(branch?.radius_m ?? 50)} />
        <label className="bu-check">
          <input type="checkbox" id="br-active" defaultChecked={branch ? branch.active : true} />
          <span>{s.stActive}</span>
        </label>
      </DialogForm>
    </>
  );
}

export function RemoveBranchDialog({ branch, send }: { branch: StBranch; send: StSend }) {
  const { lang, closeModal } = useMonitor();
  const s = staffTexts[lang];
  const open = useOpen();
  return (
    <ConfirmDialog title={fill(s.stRemoveBranchTitle, { name: branch.name })} lead={s.stRemoveBranchLead} go={s.stRemove}
      tone="danger" action={async () => {
        await send("/api/staff/branches/remove", { id: branch.id });
        if (open.current) closeModal();
      }} />
  );
}

/* ------------------------------------------------------------------ importing a file */

export function ImportDialog({ took }: { took: (done: ImportDone) => void }) {
  const { lang, server, closeModal } = useMonitor();
  const s = staffTexts[lang];
  const open = useOpen();
  const [file, setFile] = useState<File | null>(null);
  const [seen, setSeen] = useState<ImportPreview | null>(null);
  const [columns, setColumns] = useState<Columns>({});
  const [reading, setReading] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const asked = useRef(0);                                  // only the newest preview's answer counts

  /** Read the file again on the server: another sheet or header row (the columns guessed again), or other columns. */
  const look = async (f: File, sheet?: string, headerRow?: number, cols?: Columns | null) => {
    const mine = ++asked.current;
    setReading(true);
    setFailed(null);
    try {
      const found = await server.upload<ImportPreview>(importPath("preview", f.name, lang, sheet, headerRow, cols), f);
      if (mine !== asked.current || !open.current) return;
      setSeen(found);
      setColumns(found.columns ?? {});
    } catch (err) {
      if (mine === asked.current && open.current) {
        setSeen(null);
        setFailed(errorText(err));
      }
    } finally {
      if (mine === asked.current && open.current) setReading(false);
    }
  };
  const pick = (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0] ?? null;
    setFile(f);
    setSeen(null);
    if (f) void look(f);
  };
  const setColumn = (field: string, col: string) => {
    if (!file || !seen) return;
    const next = chosen({ ...columns, [field]: col });
    setColumns(next);
    void look(file, seen.sheet, seen.header_row, next);
  };
  const plan = seen?.plan ?? null;
  const ready = Boolean(file && seen && plan && plan.add + plan.update > 0 && !reading);
  const submit = async () => {
    if (!file) throw new Error(s.stChooseFile);
    if (!seen || !ready) throw new Error(seen?.problem || (reading ? s.stPreviewing : s.stNothing));
    const done = await server.upload<ImportDone>(
      importPath("apply", file.name, lang, seen.sheet, seen.header_row, chosen(columns)), file);
    took(done);
    if (open.current) closeModal();
  };
  return (
    <>
      <h3>{s.stImportTitle}</h3>
      <p className="lead">{s.stImportLead}</p>
      <DialogForm go={s.stDoImport} onSubmit={submit} className="st-import">
        <label className="field-row" htmlFor="st-file">
          <span>{s.stFile}</span>
          <input className="input" id="st-file" type="file" accept=".xlsx,.csv" onChange={pick} />
        </label>
        <ModalError text={failed} />
        {reading && <small className="hint" role="status">{s.stPreviewing}</small>}
        {seen && file && (
          <>
            <div className="st-pair">
              {seen.sheets.length > 1 && (
                <SelectRow id="st-sheet" label={s.stSheet} value={seen.sheet}
                           onChange={(e) => void look(file, e.target.value)}>
                  {seen.sheets.map((n) => <option key={n} value={n}>{n}</option>)}
                </SelectRow>
              )}
              <InputRow id="st-header" label={s.stHeaderRow} type="number" min={1} max={30} key={`${seen.sheet}:${seen.header_row}`}
                        defaultValue={String(seen.header_row)}
                        onBlur={(e) => {
                          const n = Number(e.target.value);
                          if (n >= 1 && n !== seen.header_row) void look(file, seen.sheet, n);
                        }} />
            </div>
            <fieldset className="bu-set st-columns">
              <legend>{s.stColumns}</legend>
              {IMPORT_FIELDS.map((field) => (
                <SelectRow key={field} id={`st-col-${field}`} label={s.stField[field]} value={columns[field] ?? ""}
                           data-field={field} onChange={(e) => setColumn(field, e.target.value)}>
                  <option value="">{s.stNotImported}</option>
                  {seen.headers.map((h) => <option key={h} value={h}>{h}</option>)}
                </SelectRow>
              ))}
            </fieldset>
            {seen.personal.length > 0 && (
              <div className="hint-box st-personal">
                <Icon name="shield" className="i sm" />
                <span>{fill(s.stPersonal, { cols: seen.personal.join(", ") })}</span>
              </div>
            )}
            {seen.problem && <div className="hint-box" role="alert"><Icon name="alert" className="i sm" /><span>{seen.problem}</span></div>}
            {plan && <PlanSummary plan={plan} />}
          </>
        )}
      </DialogForm>
    </>
  );
}

/** What importing would do: how many are added, updated, already up to date and skipped (with why), the branches it
 *  adds, and what is left out of a row. */
function PlanSummary({ plan }: { plan: NonNullable<ImportPreview["plan"]> }) {
  const { lang } = useMonitor();
  const s = staffTexts[lang];
  return (
    <div className="st-plan" aria-live="polite">
      <div className="chips">
        <span className="chip ok" data-plan="add">{fill(s.stWillAdd, { n: plan.add })}</span>
        <span className="chip" data-plan="update">{fill(s.stWillUpdate, { n: plan.update })}</span>
        <span className="chip" data-plan="same">{fill(s.stWillSame, { n: plan.same })}</span>
        <span className={plan.skipped_count ? "chip appr" : "chip"} data-plan="skip">{fill(s.stWillSkip, { n: plan.skipped_count })}</span>
      </div>
      {plan.new_branches.length > 0 && <small className="hint">{fill(s.stNewBranches, { names: plan.new_branches.join(", ") })}</small>}
      {(plan.skipped.length > 0 || plan.notes.length > 0) && (
        <ul className="st-lines">
          {plan.skipped.map((x) => <li key={`s${x.row}`} className="bad-text">{fill(s.stRowSkip, { row: x.row, name: x.name, why: x.why })}</li>)}
          {plan.notes.map((x, i) => <li key={`n${x.row}:${i}`} className="muted">{fill(s.stRowNote, { row: x.row, name: x.name, what: x.what })}</li>)}
        </ul>
      )}
    </div>
  );
}
