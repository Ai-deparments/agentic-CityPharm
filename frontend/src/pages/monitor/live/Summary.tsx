/* A department's or an agent's page (#live?dept=… / #live?agent=…, from the sidebar): instead of the company's KPIs, a
   card with who it is — the department's name and colour; the agent's persona, name and role — and its numbers for the
   range: questions, answered, failed, needing a look (these two show only those questions below) and what its AI
   work cost. A department lists its AI staff as rows with their own numbers, each opening that agent's page. The way
   back to the Overview is at the top. The numbers are the KPIs' own (stats.agents), added up (org.ts). */
import { CountUp } from "../../../components/CountUp";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { vars } from "../bits";
import { useMonitor } from "../context";
import { initials } from "../format";
import {
  agentHref, agentLabel, agentsOf, deptColour, deptHref, deptOfAgent, useOrgNumbers, ZERO, type Numbers,
} from "../org";

/** The card for the page shown, or nothing on the Overview. An agent's page wins over a department's (as the list). */
export function Summary() {
  const { route } = useMonitor();
  const { dept, agent } = route.filters;
  if (agent) return <AgentSummary id={agent} />;
  if (dept) return <DeptSummary id={dept} />;
  return null;
}

/** The way back: to the Overview, and from an agent's page to its department's. An account limited to some
 *  departments has no Overview: only the way back to the department. */
function Back({ dept }: { dept?: { id: string; name: string } }) {
  const { t, me, route } = useMonitor();
  const limited = Boolean(me?.departments);
  if (limited && !dept) return null;
  return (
    <nav className="os-back" aria-label={t.backOverview}>
      {!limited && <a href="#live"><Icon name="left" className="i sm" />{t.backOverview}</a>}
      {dept && (
        <>
          {!limited && <span className="sep" aria-hidden="true">/</span>}
          <a href={deptHref(dept.id, route.range)} data-dept={dept.id}>
            {limited && <Icon name="left" className="i sm" />}{dept.name}
          </a>
        </>
      )}
    </nav>
  );
}

function RangeTag() {
  const { t, stats, route } = useMonitor();
  const range = stats?.range || route.range;
  return <span className="os-range">{({ today: t.today, "7d": t.d7, "30d": t.d30 } as Record<string, string>)[range] ?? range}</span>;
}

function DeptSummary({ id }: { id: string }) {
  const { t, f, meta, stats } = useMonitor();
  const numbers = useOrgNumbers();
  const dept = f.deptById(id);
  const colour = deptColour(dept);
  const staff = agentsOf(meta, id);
  for (const row of stats?.agents ?? []) {                 // an agent the company no longer has, still with numbers
    if (!staff.includes(row.agent) && deptOfAgent(meta, row.agent) === id) staff.push(row.agent);
  }
  return (
    <section className="org-sum" id="org-summary" data-dept={id} aria-labelledby="org-summary-name" style={vars({ c: colour })}>
      <Back />
      <div className="os-head">
        <span className="os-mark" aria-hidden="true">{initials(dept.name)}</span>
        <div className="os-title">
          <h2 id="org-summary-name">{dept.name}</h2>
          <p className="os-sub">{fill(t.osStaffN, { n: staff.length })}</p>
        </div>
        <RangeTag />
      </div>
      <Tiles n={numbers.depts.get(id)} known={numbers.known} />
      <Staff ids={staff} />
    </section>
  );
}

function AgentSummary({ id }: { id: string }) {
  const { f, meta } = useMonitor();
  const numbers = useOrgNumbers();
  const a = meta?.agents[id];
  const dept = f.deptById(deptOfAgent(meta, id));
  const colour = deptColour(dept);
  const name = f.agentName(id);
  return (
    <section className="org-sum" id="org-summary" data-agent={id} aria-labelledby="org-summary-name" style={vars({ c: colour })}>
      <Back dept={dept} />
      <div className="os-head">
        <span className="os-mark agent" aria-hidden="true">{initials(name)}</span>
        <div className="os-title">
          <h2 id="org-summary-name">{name}</h2>
          <p className="os-sub">{[a?.persona ? a.name : "", dept.name].filter(Boolean).join(" · ")}</p>
          {a?.role && a.role !== a.name && <p className="os-role">{a.role}</p>}
        </div>
        <RangeTag />
      </div>
      <Tiles n={numbers.agents.get(id)} known={numbers.known} />
    </section>
  );
}

/** The five numbers. Failed and needing a look are buttons: only those questions below (again: all of them). */
function Tiles({ n, known }: { n: Numbers | undefined; known: boolean }) {
  const { t, f, meta, stats, route, filter } = useMonitor();
  if (!stats) {
    return (
      <div className="os-nums">
        {Array.from({ length: 5 }, (_, i) => (
          <div className="kpi skel" key={i}><span className="sk" /><span className="sk big" /><span className="sk" /></div>
        ))}
      </div>
    );
  }
  const v = n ?? ZERO;
  const num = (x: number) => (known ? f.num(x) : "—");
  const pct = v.questions ? Math.round((v.answered / v.questions) * 100) : null;
  const sub = meta?.provider === "claude-code";
  const status = route.filters.status;
  return (
    <div className="os-nums">
      <div className="kpi" data-n="questions">
        <span className="label"><Icon name="chat" className="i sm" />{t.kQuestions}</span>
        <span className="value"><CountUp text={num(v.questions)} /></span>
        <span className="sub">{known && !v.questions ? t.osNoQuestions : ""}</span>
      </div>
      <div className="kpi" data-n="answered">
        <span className="label"><Icon name="check" className="i sm" />{t.kAnswered}</span>
        <span className="value"><CountUp text={num(v.answered)} /></span>
        <span className="sub">{pct === null ? "" : fill(t.osOfQuestions, { p: pct })}</span>
      </div>
      <button type="button" className={v.failed ? "kpi bad" : "kpi"} data-n="failed" aria-pressed={status === "failed"}
              onClick={() => filter("status", "failed")}>
        <span className="label"><Icon name="alert" className="i sm" />{t.failed}</span>
        <span className="value"><CountUp text={num(v.failed)} /></span>
        <span className="sub">{v.refused ? fill(t.osRefused, { n: f.num(v.refused) }) : ""}</span>
      </button>
      <button type="button" className={v.flagged ? "kpi alert" : "kpi"} data-n="flagged" aria-pressed={status === "flagged"}
              onClick={() => filter("status", "flagged")}>
        <span className="label"><Icon name="flag" className="i sm" />{t.kFlagged}</span>
        <span className="value"><CountUp text={num(v.flagged)} /></span>
        <span className="sub">{known ? (v.flagged ? t.flaggedSub : t.allClear) : ""}</span>
      </button>
      <div className="kpi" data-n="cost">
        <span className="label"><Icon name="coin" className="i sm" />{sub ? t.subscription : t.osSpent}</span>
        <span className="value"><CountUp text={sub || !known ? "—" : f.money(v.cost)} /></span>
        <span className="sub">{sub ? t.subNote : t.osSpentSub}</span>
      </div>
    </div>
  );
}

/** A department's AI staff with their numbers; a row opens the agent's page. On a narrow page each number carries its
 *  name (the column heads are only for the eye, the names are always there for a screen reader). */
function Staff({ ids }: { ids: string[] }) {
  const { t, f, meta, route } = useMonitor();
  const numbers = useOrgNumbers();
  const sub = meta?.provider === "claude-code";
  if (!ids.length) return <p className="os-empty">{t.osNoStaff}</p>;
  const cell = (label: string, value: string, cls = "") => (
    <span className={["os-n", cls].filter(Boolean).join(" ")}><span className="os-l">{label}</span>{value}</span>
  );
  return (
    <div className="os-staff">
      <h3>{t.osStaff}</h3>
      <div className="os-row os-cols" aria-hidden="true">
        <span>{t.agent}</span><span>{t.kQuestions}</span><span>{t.kAnswered}</span><span>{t.failed}</span>
        <span>{t.kFlagged}</span><span>{sub ? t.subscription : t.osSpent}</span>
      </div>
      {ids.map((id) => {
        const v = numbers.agents.get(id) ?? ZERO;
        const { main, sub: role } = agentLabel(meta, id);
        const num = (x: number) => (numbers.known ? f.num(x) : "—");
        return (
          <a key={id} href={agentHref(id, route.range)} className="os-row" data-agent={id}>
            <span className="os-who">
              <span className="av agent sm" aria-hidden="true">{initials(main)}</span>
              <span className="os-name"><b>{main}</b>{role && <small>{role}</small>}</span>
            </span>
            {cell(t.kQuestions, num(v.questions))}
            {cell(t.kAnswered, num(v.answered))}
            {cell(t.failed, num(v.failed), v.failed ? "bad" : "")}
            {cell(t.kFlagged, num(v.flagged), v.flagged ? "bad" : "")}
            {cell(sub ? t.subscription : t.osSpent, sub || !numbers.known ? "—" : f.money(v.cost))}
          </a>
        );
      })}
    </div>
  );
}
