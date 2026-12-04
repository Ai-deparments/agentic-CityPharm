/* Costs (#costs): where the AI's money went in the range — the total against the period before, today against the
   daily budget, a question's average price, the parts scheduled work and delegations took, the prompt cache; spending
   over time; by what started the work; per agent and model; the dearest work (a question opens in the detail panel)
   and every scheduled task's price. Loaded as Insights is (useRangeData); the numbers and bars tell more on hover
   (data-tip → #tip). On the subscription (provider claude-code) no money is counted: tokens and counts only. */
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { CountUp } from "../../../components/CountUp";
import { Icon } from "../../../components/Icon";
import { fill, type Lang } from "../../../lib/i18n";
import { AgentAvatar, LoadingPanel, vars } from "../bits";
import { type Monitor, type ViewProps, useMonitor } from "../context";
import { hue } from "../format";
import { Delta } from "../live/Kpis";
import { useRangeData } from "../people/useRangeData";
import type { MonitorTexts } from "../texts";
import { CHART_H, COST_AXIS, type CostBucket, type CostsResponse, cacheShare, delegated, kindShare, layoutCosts, pct,
  perQuestion, tokensIn } from "./costs";
import { type CostsTexts, moreTexts } from "./moreTexts";

type Format = Monitor["f"];

export function CostsView({ active, visit }: ViewProps) {
  const { t, f, meta, lang, openItem } = useMonitor();
  const { data, failed } = useRangeData<CostsResponse>("costs", "/api/monitor/costs", active, visit);
  const sub = meta?.provider === "claude-code";
  return (
    <div id="costs-page">
      {data ? <Costs d={data} active={active} t={t} m={moreTexts[lang]} f={f} lang={lang} sub={sub} open={openItem} />
        : !failed && <LoadingPanel />}
    </div>
  );
}

interface CostsProps {
  d: CostsResponse;
  active: boolean;
  t: MonitorTexts;
  m: CostsTexts;
  f: Format;
  lang: Lang;
  /** On the subscription (provider claude-code): no money. */
  sub: boolean;
  open: (id: number, push: boolean) => void;
}

const Costs = memo(function Costs({ d, active, t, m, f, lang, sub, open }: CostsProps) {
  const money = (v: number) => (sub ? "—" : f.money(v));
  const share = (v: number | null) => (v === null ? "—" : `${v}%`);
  const when = (iso: string | null) => (iso ? `${f.dayLabel(iso)} ${f.hhmm(iso)}` : "");
  const unit = d.range === "today" ? t.unitHour : t.unitDay;
  const question = perQuestion(d.kinds);
  const asked = d.kinds.find((k) => k.kind === "question")?.started ?? 0;
  const delegatedCost = delegated(d.kinds);
  const cache = cacheShare(d.total);
  const used = d.budget ? Math.min(100, (d.spent_today / d.budget) * 100) : 0;
  const top = Math.max(0, ...d.kinds.map((k) => k.cost));

  return (
    <>
      {sub && <p className="note" id="costs-sub">{m.subNoMoney}</p>}
      <div className="kpis" id="cost-kpis">
        <div className="kpi">
          <span className="label"><Icon name="coin" className="i sm" />{m.kSpent}</span>
          <span className="value"><CountUp text={money(d.total.cost)} /></span>
          <span className="sub">{!sub && <Delta cur={d.total.cost} prev={d.prev_cost} today={d.range === "today"} t={t} />}</span>
        </div>
        <div className="kpi">
          <span className="label"><Icon name="clock" className="i sm" />{m.kToday}</span>
          <span className="value"><CountUp text={money(d.spent_today)} /></span>
          <span className="sub">{sub ? t.subNote : fill(t.budgetOf, { b: d.budget })}</span>
          {!sub && (
            <div className={used > 95 ? "meter over" : used > 75 ? "meter hot" : "meter"}>
              <i style={vars({ w: used.toFixed(1) })} />
            </div>
          )}
        </div>
        <div className="kpi">
          <span className="label"><Icon name="chat" className="i sm" />{m.kPerQuestion}</span>
          <span className="value"><CountUp text={question === null ? "—" : money(question)} /></span>
          <span className="sub">{asked ? fill(m.perQuestionSub, { n: f.num(asked) }) : m.noQuestions}</span>
        </div>
        <div className="kpi">
          <span className="label"><Icon name="clock" className="i sm" />{m.kScheduled}</span>
          <span className="value"><CountUp text={share(kindShare(d, "schedule"))} /></span>
          <span className="sub">{m.scheduledSub}</span>
        </div>
        <div className="kpi">
          <span className="label"><Icon name="org" className="i sm" />{m.kDelegated}</span>
          <span className="value"><CountUp text={share(pct(delegatedCost, d.total.cost))} /></span>
          <span className="sub">{fill(m.delegatedSub, { v: money(delegatedCost) })}</span>
        </div>
        <div className="kpi">
          <span className="label"><Icon name="insights" className="i sm" />{m.kCache}</span>
          <span className="value"><CountUp text={share(cache)} /></span>
          <span className="sub">{cache === null ? m.noCache : m.cacheSub}</span>
        </div>
      </div>

      <div className="panel">
        <h3>{m.spendTitle}</h3>
        <p className="lead">{fill(m.spendLead, { unit })}</p>
        <CostChart series={d.series} hourly={d.range === "today"} active={active} title={m.spendTitle} f={f} lang={lang}
                   money={money} />
      </div>

      <div className="panel" id="cost-kinds">
        <h3>{m.kindsTitle}</h3>
        <p className="lead">{m.kindsLead}</p>
        {d.kinds.length ? (
          <div className="hbars">
            {d.kinds.map((k) => {
              const label = m.kindNames[k.kind] || k.kind;
              return (
                <div className="hbar" key={k.kind} data-kind={k.kind}
                     data-tip={fill(m.kindTip, { n: f.num(k.calls), d: money(k.delegated) })}>
                  <span className="lbl"><span className="dot" style={vars({ c: hue(k.kind) })} /><span title={label}>{label}</span></span>
                  <span className="track"><i style={vars({ c: hue(k.kind), w: top ? ((k.cost / top) * 100).toFixed(1) : 0 })} /></span>
                  <span className="v">{sub ? f.num(k.calls) : f.money(k.cost)}</span>
                </div>
              );
            })}
          </div>
        ) : <p className="note">{t.nothingYet}</p>}
      </div>

      <div className="panel" id="cost-models">
        <h3>{m.modelsTitle}</h3>
        <p className="lead">{m.modelsLead}</p>
        {d.models.length ? (
          <div className="scroll-x">
            <table className="table">
              <thead>
                <tr>
                  <th>{t.model}</th><th className="r">{t.calls}</th><th className="r">{t.tokensIn}</th>
                  <th className="r">{m.cacheRead}</th><th className="r">{m.cacheWrite}</th><th className="r">{t.tokensOut}</th>
                  {!sub && <th className="r">{t.cost}</th>}
                </tr>
              </thead>
              <tbody>
                {d.models.map((x, i) => (
                  <tr key={`${x.model}:${i}`}>
                    <td>{x.model ? f.model(x.model) : ""}</td>
                    <td className="r">{f.num(x.calls)}</td>
                    <td className="r">{f.num(x.input)}</td>
                    <td className="r">{f.num(x.cache_read)}</td>
                    <td className="r">{f.num(x.cache_write)}</td>
                    <td className="r">{f.num(x.output)}</td>
                    {!sub && <td className="r">{f.money(x.cost)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="note">{t.nothingYet}</p>}
      </div>

      <div className="panel" id="cost-agents">
        <h3>{m.agentsTitle}</h3>
        <p className="lead">{m.agentsLead}</p>
        {d.agents.length ? (
          <div className="scroll-x">
            <table className="table">
              <thead>
                <tr>
                  <th>{t.agent}</th><th className="r">{t.calls}</th><th className="r">{t.tokensIn}</th>
                  <th className="r">{t.tokensOut}</th><th className="r">{m.cacheCol}</th>
                  {!sub && <th className="r">{t.cost}</th>}{!sub && <th className="r">{m.shareCol}</th>}
                </tr>
              </thead>
              <tbody>
                {d.agents.map((a) => (
                  <tr key={a.agent} data-tip={a.models.map((x) => f.model(x)).join(", ")}>
                    <td>
                      <div className="agent-cell">
                        <AgentAvatar id={a.agent} />
                        <span><b>{f.agentName(a.agent)}</b><small>{f.agentSub(a.agent)}</small></span>
                      </div>
                    </td>
                    <td className="r">{f.num(a.calls)}</td>
                    <td className="r">{f.num(tokensIn(a))}</td>
                    <td className="r">{f.num(a.output)}</td>
                    <td className="r">{share(cacheShare(a))}</td>
                    {!sub && <td className="r">{f.money(a.cost)}</td>}
                    {!sub && <td className="r">{share(pct(a.cost, d.total.cost))}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="note">{t.nothingYet}</p>}
      </div>

      <div className="panel" id="cost-dearest">
        <h3>{m.dearestTitle}</h3>
        <p className="lead">{m.dearestLead}</p>
        {d.dearest.length ? (
          <div className="scroll-x">
            <table className="table">
              <tbody>
                {d.dearest.map((x) => {
                  const text = x.text || m.noText;
                  return (
                    <tr key={x.run}>
                      <td className="cost-what">
                        <span className="mini plain">{m.kindNames[x.kind] || x.kind}</span>{" "}
                        {x.message ? (
                          <button type="button" className="linkish" title={m.openQuestion}
                                  onClick={() => open(x.message!, true)}>{text}</button>
                        ) : <span>{text}</span>}
                        <small>{when(x.at)}</small>
                      </td>
                      <td>
                        <div className="agent-cell">
                          <AgentAvatar id={x.agent} />
                          <span><b>{f.agentName(x.agent)}</b><small>{fill(m.turnsAgents, { r: f.num(x.runs), a: f.num(x.agents) })}</small></span>
                        </div>
                      </td>
                      <td className="r">{money(x.cost)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : <p className="note">{t.nothingYet}</p>}
      </div>

      <div className="panel" id="cost-schedules">
        <h3>{m.schedulesTitle}</h3>
        <p className="lead">{m.schedulesLead}</p>
        {d.schedules.length ? (
          <div className="scroll-x">
            <table className="table">
              <thead>
                <tr>
                  <th>{t.agent}</th><th>{m.kindNames.schedule}</th><th className="r">{m.timesCol}</th>
                  {!sub && <th className="r">{m.perRun}</th>}{!sub && <th className="r">{t.cost}</th>}
                </tr>
              </thead>
              <tbody>
                {d.schedules.map((s, i) => (
                  <tr key={`${s.agent}:${i}`}>
                    <td>
                      <div className="agent-cell">
                        <AgentAvatar id={s.agent} />
                        <span><b>{f.agentName(s.agent)}</b><small>{f.agentSub(s.agent)}</small></span>
                      </div>
                    </td>
                    <td className="cost-what">{s.task || m.noText}</td>
                    <td className="r">{f.num(s.times)}</td>
                    {!sub && <td className="r">{f.money(s.times ? s.cost / s.times : 0)}</td>}
                    {!sub && <td className="r">{f.money(s.cost)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="note">{t.nothingYet}</p>}
      </div>
    </>
  );
});

interface ChartProps {
  series: CostBucket[];
  hourly: boolean;
  active: boolean;
  title: string;
  f: Format;
  /** Measured again when it changes, as the questions chart is. */
  lang: Lang;
  money: (v: number) => string;
}

/** A column per hour (today) or day, as wide as its box (measured as Insights' chart is), the sum on hover. */
const CostChart = memo(function CostChart({ series, hourly, active, title, f, lang, money }: ChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState<number | null>(null);
  const measure = useCallback(() => setWidth(Math.max(280, box.current?.clientWidth || 600)), []);

  useLayoutEffect(() => {
    if (active) measure();
    else setWidth((w) => w ?? 600);
  }, [measure, series, active, lang]);
  useEffect(() => {
    if (!active) return;
    let timer: number | undefined;
    const resized = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(measure, 150);
    };
    window.addEventListener("resize", resized);
    return () => {
      window.removeEventListener("resize", resized);
      window.clearTimeout(timer);
    };
  }, [active, measure]);

  const chart = useMemo(() => (width === null ? null : layoutCosts(series, width)), [series, width]);
  return (
    <div id="cost-chart" ref={box}>
      {chart && (
        <svg className="chart" viewBox={`0 0 ${chart.w} ${CHART_H}`} role="img" aria-label={title}>
          {chart.ticks.map(({ v, y }) => [
            <line key={`g${v}`} className="grid" x1={COST_AXIS.left} x2={chart.w} y1={y} y2={y} />,
            <text key={`t${v}`} className="axis" x={COST_AXIS.labelX} y={y + 3.5} textAnchor="end">{money(v)}</text>,
          ])}
          {chart.columns.map((c, i) => {
            const b = series[i];
            const label = hourly ? b.key : f.keyLabel(b.key);
            return (
              <g key={c.key} className="col" data-tip={`${label} · ${money(b.usd)}`}>
                <rect className="hit" x={c.hit.x} y={c.hit.y} width={c.hit.width} height={c.hit.height} />
                {c.bar && <rect className="bar" x={c.x} y={c.bar.y} width={c.bw} height={c.bar.height} rx={c.rx} />}
                {c.label && (
                  <text className="axis" x={c.x + c.bw / 2} y={COST_AXIS.labelY} textAnchor="middle">
                    {hourly ? b.key.slice(0, 2) : label}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      )}
    </div>
  );
});
