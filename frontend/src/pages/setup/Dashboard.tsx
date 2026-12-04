/* The setup page's main view: no company yet (upload the one from the office, or start a new one here), a company
   whose settings have a mistake (the steps that fix it), or the dashboard — the steps that get the company running,
   today's spending and the start/stop buttons, backups, documents, more settings. Buttons say what they do; the page
   (SetupPage) does it. */
import type { CSSProperties } from "react";
import { fill, type Lang } from "../../lib/i18n";
import { allSet, backupLine, say, size, steps, type Company, type Step } from "./overview";
import type { SetupKey, SetupTexts } from "./texts";

/** What a button asks the page to do: "step:key", "svc:stop", "docs:del" with the document's path … */
export type Act = (action: string, arg?: string) => void;

interface Common {
  t: SetupTexts;
  act: Act;
  working: string | null;                 // the action running now: its button waits, with what it is doing
}

export function Welcome({ t, act, home }: { t: SetupTexts; act: Act; home: string }) {
  return (
    <section className="welcome">
      <h1>{t.wTitle}</h1>
      <p className="lead">{t.wLead}</p>
      <div className="choices">
        <button type="button" className="choice main" onClick={() => act("zip")}>
          <span className="ico" aria-hidden="true">⇪</span>
          <b>{t.wZipTitle}</b>
          <span>{fill(t.wZipText, { path: home })}</span>
          <span className="cta">{t.wZipBtn}</span>
        </button>
        <button type="button" className="choice" onClick={() => act("step:new")}>
          <span className="ico" aria-hidden="true">✦</span>
          <b>{t.wNewTitle}</b>
          <span>{t.wNewText}</span>
          <span className="cta">{t.wNewBtn}</span>
        </button>
      </div>
      <p className="muted small">{t.wOne}</p>
    </section>
  );
}

export function Broken({ t, act, company }: { t: SetupTexts; act: Act; company: Company }) {
  return (
    <>
      <div className="banner bad">
        <b>{fill(t.companyError, { e: company.error ?? "" })}</b>
        <span className="mono">{company.folder}</span>
      </div>
      <div className="buttons wide">
        <button type="button" className="ghost" onClick={() => act("step:company")}>{t.mCompany}</button>
        <button type="button" className="ghost" onClick={() => act("step:org")}>{t.mOrg}</button>
        <button type="button" className="ghost" onClick={() => act("doctor")}>{t.mDoctor}</button>
        <button type="button" className="ghost" onClick={() => act("logs")}>{t.mLogs}</button>
      </div>
    </>
  );
}

interface DashProps extends Common {
  lang: Lang;
  company: Company;
  platform: string;
  operator: boolean;                      // the one-time key's holder: the company should get its web accounts
  dept: string;
  onDept: (dept: string) => void;
}

export function Dashboard({ t, act, working, lang, company: c, platform, operator, dept, onDept }: DashProps) {
  const list = steps(c, platform);
  const linked = c.people.filter((p) => p.linked).length;
  const share = c.budget > 0 ? Math.min(1, c.spent / c.budget) : 0;
  const button = (action: string, label: SetupKey, busyLabel: SetupKey, className = "ghost") => (
    <button type="button" className={className} disabled={working === action} onClick={() => act(action)}>
      {working === action ? t[busyLabel] : t[label]}
    </button>
  );
  return (
    <>
      {operator && c.db?.ok && (
        <div className="owner-card"><span><b>{t.ownerTitle}</b> {t.ownerText}</span></div>
      )}
      <section className="hero">
        <div>
          <h1>{c.name}</h1>
          <p className="muted">{fill(t.staff, { d: c.departments, a: c.agents })} · <span className="mono">{c.folder}</span></p>
        </div>
      </section>
      {allSet(list) && (
        <div className="banner ok"><b>{t.allSet}</b><span>{t.handover}</span></div>
      )}
      <div className="grid">
        <section className="card span2">
          <h2>{t.stepsTitle}</h2>
          <ol className="steps">{list.map((s) => <StepRow key={s.title} t={t} step={s} act={act} />)}</ol>
        </section>
        <section className="card">
          <h2>{t.today}</h2>
          {c.provider === "claude-code" ? (
            <p>{t.spendSub}</p>
          ) : (
            <>
              <p>{fill(t.spend, { s: c.spent.toFixed(2), b: c.budget.toFixed(2) })}</p>
              <div className={share >= 1 ? "bar full" : "bar"}><span style={{ "--w": `${Math.round(share * 100)}%` } as CSSProperties} /></div>
            </>
          )}
          <p className="muted small">{fill(t.approvals, { n: c.approvals })} · {fill(t.people, { n: c.people.length, linked })}</p>
          <div className="row">
            {c.running ? (
              <>
                {button("svc:restart", "bRestart", "working")}
                {button("svc:stop", "bStop", "working", "ghost danger")}
              </>
            ) : button("svc:start", "bStartNow", "working")}
          </div>
        </section>
        <section className="card">
          <h2>{t.backups}</h2>
          <p>{say(t, backupLine(c.backup, lang))}</p>
          <p className="muted small">{t.bkHere}</p>
          <div className="row">
            {button("bk:make", "bkMake", "bkWorking")}
            {button("bk:check", "bkCheck", "bkWorking")}
          </div>
        </section>
        <section className="card">
          <h2>{t.docs}</h2>
          <p className="muted small">{t.docsText}</p>
          <ul className="docs">
            {c.documents.length ? c.documents.map((d) => (
              <li key={d.path}>
                <span className="mono">{d.path}</span>
                <small>{size(d.size)}</small>
                <button type="button" className="icon" aria-label={fill(t.docsDelete, { name: d.path })}
                        onClick={() => act("docs:del", d.path)}>✕</button>
              </li>
            )) : <li className="muted">{t.docsNone}</li>}
          </ul>
          <div className="row">
            <label className="small muted" htmlFor="docs-dept">{t.docsFor}</label>
            <select id="docs-dept" className="inline" value={c.teams.some((x) => x.id === dept) ? dept : ""}
                    onChange={(e) => onDept(e.target.value)}>
              <option value="">{t.docsEveryone}</option>
              {c.teams.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
            <button type="button" className="ghost" onClick={() => act("docs:add")}>{t.docsAdd}</button>
          </div>
        </section>
        <section className="card">
          <h2>{t.more}</h2>
          <div className="buttons">
            <button type="button" className="ghost" onClick={() => act("step:company")}>{t.mCompany}</button>
            <button type="button" className="ghost" onClick={() => act("step:org")}>{t.mOrg}</button>
            <button type="button" className="ghost" onClick={() => act("step:connect")}>{t.mConnect}</button>
            <button type="button" className="ghost" onClick={() => act("step:fronts")}>{t.mFronts}</button>
            <button type="button" className="ghost" onClick={() => act("doctor")}>{t.mDoctor}</button>
            <button type="button" className="ghost" onClick={() => act("logs")}>{t.mLogs}</button>
          </div>
        </section>
      </div>
    </>
  );
}

function StepRow({ t, step: s, act }: { t: SetupTexts; step: Step; act: Act }) {
  const icon = { ok: "✓", warn: "!", bad: "✗", info: "•" }[s.status];
  return (
    <li className={`step ${s.status}${s.next ? " next" : ""}`}>
      <span className="dot" aria-hidden="true">{icon}</span>
      <div className="what">
        <b>{t[s.title]}</b>
        <small>{say(t, s.text)}</small>
      </div>
      {s.act && s.label ? (
        <button type="button" className={s.next ? "primary" : "ghost"} onClick={() => act(s.act!)}>{t[s.label]}</button>
      ) : <span />}
    </li>
  );
}
