/* One department of the Departments view (monitor.js renderOrg's card, deptChip, orgAgentRow): its switch, what it
   costs, whether the license covers it, and its AI staff with their own switches. Every value shown is the one after
   Apply (the changes waiting included); the totals above the cards are the server's. */
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { vars } from "../bits";
import { useMonitor } from "../context";
import type { MonitorTexts } from "../texts";
import { agentOn, deptOn, deptPending } from "./pending";
import type { OrgAgent, OrgDept, OrgMode, Pending } from "./types";

interface Props {
  d: OrgDept;
  pending: Pending;
  manage: boolean;
  contact: string;
  open: boolean;
  onOpen: (id: string, open: boolean) => void;
  onDept: (d: OrgDept, on: boolean) => void;
  onAgent: (d: OrgDept, a: OrgAgent, on: boolean) => void;
}

export function DeptCard({ d, pending, manage, contact, open, onOpen, onDept, onAgent }: Props) {
  const { t, f, lang } = useMonitor();
  const on = deptOn(pending, d);
  const staffOn = d.agents.filter((a) => agentOn(pending, a));
  const cost = on ? staffOn.reduce((sum, a) => sum + Number(a.cost || 0), 0) : 0;
  const st = !on ? "off" : !d.covered ? "license" : "on";
  const meta = [on ? fill(t.orgStaffOn, { n: staffOn.length, m: d.agents.length }) : fill(t.orgStaffOff, { m: d.agents.length })];
  if (on && cost) meta.push(fill(t.orgCostMonth, { c: f.usd(cost) }));
  if (d.always_on) meta.push(t.orgAlways);
  const locked = !manage || d.always_on;
  return (
    <article className={`dept-card st-${st}${d.id in pending.departments ? " changed" : ""}`} data-dept={d.id}
             style={vars({ c: d.color })}>
      <header>
        <span className="dept-dot" />
        <div className="dept-name">
          <b>{d.name}</b>
          <small>{[shown(d.persona, lang), shown(d.title, lang)].filter(Boolean).join(" · ")}</small>
        </div>
        <DeptChip d={d} on={on} pending={pending} />
        <label className="switch">
          <input type="checkbox" data-org-dept={d.id} checked={on} disabled={locked} aria-label={d.name}
                 onChange={(e) => onDept(d, e.currentTarget.checked)} />
          <span />
        </label>
      </header>
      <p className="dept-meta">{meta.join(" · ")}</p>
      {on && !d.covered && (
        <div className="hint-box bad">
          <Icon name="shield" className="i sm" />
          <span>{fill(t.orgLicenseNeed, { contact: contact || t.orgUs })}</span>
        </div>
      )}
      <details className="org-staff" data-dept-open={d.id} open={open}
               onToggle={(e) => onOpen(d.id, e.currentTarget.open)}>
        <summary>
          <Icon name="right" className="i sm" />
          {fill(t.orgStaff, { n: d.agents.length })}
        </summary>
        <ul>
          {d.agents.map((a) => (
            <AgentRow key={a.id} d={d} a={a} deptLive={on} pending={pending} locked={locked} onAgent={onAgent} />
          ))}
        </ul>
      </details>
    </article>
  );
}

/** First match wins: a change waiting, off, not in the license, running or nobody on. */
function DeptChip({ d, on, pending }: { d: OrgDept; on: boolean; pending: Pending }) {
  const { t } = useMonitor();
  if (deptPending(pending, d)) return <span className="src demo">{t.stPending}</span>;
  if (!on) return <span className="src none">{t.stOff}</span>;
  if (!d.covered) return <span className="src err">{t.stLicense}</span>;
  return d.running ? <span className="src real">{t.stOn}</span> : <span className="src demo">{t.stNobody}</span>;
}

const MODES: Record<string, "shModeReal" | "shModeMock" | "shModeOff"> = {
  real: "shModeReal", mock: "shModeMock", off: "shModeOff",
};

/** How an agent's system is used: real data, demo data, off — anything else is "no system chosen". */
function modeText(t: MonitorTexts, mode: OrgMode): string {
  return Object.hasOwn(MODES, mode) ? t[MODES[mode]] : t.orgNoSystem;
}

function AgentRow({ d, a, deptLive, pending, locked, onAgent }: {
  d: OrgDept;
  a: OrgAgent;
  deptLive: boolean;
  pending: Pending;
  locked: boolean;
  onAgent: (d: OrgDept, a: OrgAgent, on: boolean) => void;
}) {
  const { t, f, lang } = useMonitor();
  const on = agentOn(pending, a);
  const live = deptLive && on;
  const chips: string[] = [];
  if (a.copies > 1) chips.push(fill(a.per === "category" ? t.orgPerCategory : t.orgPerBranch, { n: a.copies }));
  if (a.kind === "job") chips.push(t.orgJob);
  const persona = shown(a.persona, lang);
  const needs = a.needs || [];
  return (
    <li className={`org-agent${live ? " on" : ""}${a.id in pending.agents ? " changed" : ""}`}>
      <label className="switch sm">
        <input type="checkbox" data-org-agent={a.id} checked={on} disabled={locked} aria-label={a.name}
               onChange={(e) => onAgent(d, a, e.currentTarget.checked)} />
        <span />
      </label>
      <div className="org-who">
        <b>{a.name}</b>
        {persona && <>{" "}<small>{persona}</small></>}
        {" "}
        {chips.map((c) => <span key={c} className="mini plain">{c}</span>)}
        {live && !a.covered && <span className="mini err">{t.orgNotLicensed}</span>}
        <span className="org-role">{a.role}</span>
        {needs.length > 0 && (
          <small className="org-needs">
            <Icon name="plug" className="i sm" />
            <span>{needs.map((n) => `${n.name}: ${modeText(t, n.mode)}`).join(" · ")}</span>
          </small>
        )}
      </div>
      <span className="org-cost">{live && a.cost ? fill(t.orgCost, { c: f.usd(a.cost) }) : ""}</span>
    </li>
  );
}

/** A name the server copies from the YAML as it is written: a text today, maybe one per language one day. */
function shown(value: unknown, lang: string): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number") return String(value);
  if (typeof value === "object") {
    const byLang = value as Record<string, unknown>;
    const found = byLang[lang] ?? byLang.en;
    return typeof found === "string" ? found : "";
  }
  return "";
}
