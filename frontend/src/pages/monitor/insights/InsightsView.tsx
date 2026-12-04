/* Insights (#insights): what the company's AI did in the range — questions over time, per department and channel,
   the agents' work, the systems and tools they used, the models and what they cost, the busiest hours. As the old
   page drew it (monitor.js loadInsights, renderInsights, hbars): nothing here is clicked; the bars, columns and cells
   tell their numbers on hover (data-tip → #tip). On the subscription (provider claude-code) no money is shown. The
   panels are drawn again only when what they show changes (the answer, the language, shown or hidden): not on the
   stream's events, which change the monitor's context all day (the old page did no work here for them). */
import { Fragment, memo } from "react";
import { fill, type Lang } from "../../../lib/i18n";
import { AgentAvatar, LoadingPanel, vars } from "../bits";
import { type Monitor, type ViewProps, useMonitor } from "../context";
import { APP_COLOUR, hue } from "../format";
import { useRangeData } from "../people/useRangeData";
import type { MonitorTexts } from "../texts";
import { ActivityChart } from "./ActivityChart";
import type { InsightsResponse } from "./insights";

type Format = Monitor["f"];

const TELEGRAM_COLOUR = "#2f8fd8";
const NOT_SHOWN = new Set(["delegate", "report"]);       // the agents' own steps, not what they looked up

export function InsightsView({ active, visit }: ViewProps) {
  const { t, f, meta, lang } = useMonitor();
  const { data, failed } = useRangeData<InsightsResponse>("insights", "/api/monitor/insights", active, visit);
  const sub = meta?.provider === "claude-code";
  return (
    <div id="insights-page">
      {data ? <Insights d={data} active={active} t={t} f={f} lang={lang} sub={sub} /> : !failed && <LoadingPanel />}
    </div>
  );
}

interface Row {
  key: string;
  label: string;
  c: string;
  n: number;
  tip?: string;
}

interface InsightsProps {
  d: InsightsResponse;
  active: boolean;
  t: MonitorTexts;
  f: Format;
  lang: Lang;
  /** On the subscription (provider claude-code): no money. */
  sub: boolean;
}

const Insights = memo(function Insights({ d, active, t, f, lang, sub }: InsightsProps) {
  const unit = d.range === "today" ? "hour" : "day";

  const byDept = new Map<string, Row>();
  for (const a of d.agents) {
    const dept = f.deptOf(a.agent);
    const row = byDept.get(dept.id) || { key: dept.id, label: dept.name, c: dept.color || hue(dept.id), n: 0 };
    row.n += a.questions;
    byDept.set(dept.id, row);
  }
  const depts = [...byDept.values()].filter((r) => r.n).sort((a, b) => b.n - a.n);
  const fronts = d.fronts.map((x): Row => {
    const front = f.frontOf(x.front);
    return { key: x.front, label: front.label, c: front.type === "api" ? APP_COLOUR : TELEGRAM_COLOUR, n: x.questions,
      tip: `${t.peopleCol}: ${x.people}` };
  });
  const tools = d.tools.filter((x) => !NOT_SHOWN.has(x.name));

  return (
    <>
      <div className="panel">
        <h3>{t.activity}</h3>
        <p className="lead">{fill(t.activityLead, { unit: unit === "hour" ? t.unitHour : t.unitDay })}</p>
        <ActivityChart series={d.series} unit={unit} active={active} t={t} f={f} lang={lang} />
      </div>

      <div className="grid2">
        <div className="panel"><h3>{t.depts}</h3><p className="lead">{t.deptsLead}</p><HBars rows={depts} t={t} f={f} /></div>
        <div className="panel"><h3>{t.channels}</h3><p className="lead">{t.channelsLead}</p><HBars rows={fronts} t={t} f={f} /></div>
      </div>

      <div className="panel">
        <h3>{t.agentsWork}</h3>
        <p className="lead">{t.agentsLead}</p>
        {d.work.length ? (
          <div className="scroll-x">
            <table className="table">
              <thead>
                <tr>
                  <th>{t.agent}</th><th className="r">{t.runs}</th><th className="r">{t.delegations}</th>
                  <th className="r">{t.avgTime}</th><th className="r">{t.stepsCol}</th><th className="r">{t.errorsCol}</th>
                  {!sub && <th className="r">{t.cost}</th>}
                </tr>
              </thead>
              <tbody>
                {d.work.map((w) => (
                  <tr key={w.agent}>
                    <td>
                      <div className="agent-cell">
                        <AgentAvatar id={w.agent} />
                        <span><b>{f.agentName(w.agent)}</b><small>{f.agentSub(w.agent)}</small></span>
                      </div>
                    </td>
                    <td className="r">{f.num(w.runs)}</td>
                    <td className="r">{f.num(w.delegations)}</td>
                    <td className="r">{f.dur(w.seconds)}</td>
                    <td className="r">{f.num(w.steps)}</td>
                    <td className="r">{w.failed ? <span className="mini err">{f.num(w.failed)}</span> : "0"}</td>
                    {!sub && <td className="r">{f.money(w.cost)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="note">{t.nothingYet}</p>}
      </div>

      <div className="grid2">
        <div className="panel">
          <h3>{t.tools}</h3>
          <p className="lead">{t.toolsLead}</p>
          {tools.length ? (
            <table className="table">
              <tbody>
                {tools.map((x, i) => (
                  <tr key={`${x.name}:${i}`}>
                    <td>{f.toolLabel(x.name)}</td>
                    <td className="r">{f.num(x.calls)}</td>
                    <td className="r">
                      {x.demo > 0 && <span className="mini demo">{`${t.demoShare} ${Math.round((x.demo / x.calls) * 100)}%`}</span>}
                      {x.errors > 0 && <> <span className="mini err">{fill(t.errors, { n: x.errors })}</span></>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p className="note">{t.nothingYet}</p>}
        </div>
        <div className="panel">
          <h3>{t.models}</h3>
          <p className="lead">{t.modelsLead}</p>
          {d.models.length ? (
            <table className="table">
              <thead>
                <tr>
                  <th>{t.model}</th><th className="r">{t.calls}</th><th className="r">{t.tokensIn}</th>
                  <th className="r">{t.tokensOut}</th>{!sub && <th className="r">{t.cost}</th>}
                </tr>
              </thead>
              <tbody>
                {d.models.map((m, i) => (
                  <tr key={`${m.model}:${i}`}>
                    <td>{m.model ? f.model(m.model) : ""}</td>
                    <td className="r">{f.num(m.calls)}</td>
                    <td className="r">{f.num(m.input + m.cache_read)}</td>
                    <td className="r">{f.num(m.output)}</td>
                    {!sub && <td className="r">{f.money(m.cost)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p className="note">{t.nothingYet}</p>}
        </div>
      </div>

      <div className="panel">
        <h3>{t.hours}</h3>
        <p className="lead">{t.hoursLead}</p>
        <Heat hours={d.hours} t={t} />
      </div>
    </>
  );
});

/** Horizontal bars, the longest full width; "Nothing in this period yet." without rows. */
function HBars({ rows, t, f }: { rows: Row[]; t: MonitorTexts; f: Format }) {
  if (!rows.length) return <p className="note">{t.nothingYet}</p>;
  const max = Math.max(1, ...rows.map((r) => r.n));
  return (
    <div className="hbars">
      {rows.map((r) => (
        <div className="hbar" key={r.key} data-tip={r.tip}>
          <span className="lbl"><span className="dot" style={vars({ c: r.c })} /><span title={r.label}>{r.label}</span></span>
          <span className="track"><i style={vars({ c: r.c, w: ((r.n / max) * 100).toFixed(1) })} /></span>
          <span className="v">{f.num(r.n)}</span>
        </div>
      ))}
    </div>
  );
}

/** Weekdays down, hours across (the company's clock); the busiest cell full colour, any other at least 12%. */
function Heat({ hours, t }: { hours: InsightsResponse["hours"]; t: MonitorTexts }) {
  const heat = new Map(hours.map((x) => [`${x.d}-${x.h}`, x.n]));
  const hmax = Math.max(1, ...hours.map((x) => x.n));
  const HOURS = Array.from({ length: 24 }, (_, h) => h);
  return (
    <div className="heat">
      <span />
      {HOURS.map((h) => <span className="hh" key={`h${h}`}>{h % 3 === 0 ? h : ""}</span>)}
      {t.days.map((name, i) => (
        <Fragment key={`d${i}`}>
          <span>{name}</span>
          {HOURS.map((h) => {
            const n = heat.get(`${i + 1}-${h}`) || 0;
            return (
              <span key={h} className="cell" style={vars({ w: n ? Math.max(12, Math.round((n / hmax) * 100)) : 0 })}
                    data-tip={`${name} ${String(h).padStart(2, "0")}:00 · ${fill(t.tipQuestions, { n })}`} />
            );
          })}
        </Fragment>
      ))}
    </div>
  );
}
