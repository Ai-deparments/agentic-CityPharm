/* The KPI row of the Live view (monitor.js renderKpis, delta, spark): six tiles for the range — questions (with the
   change against the previous period and a small line of the day's hours or the range's days), people, answer time,
   answered, the questions that need a look (a button: shows only them, or all again) and today's spending against
   the daily budget (on a Claude subscription: no money). Six shimmering tiles until the first numbers arrive. */
import type { ReactNode } from "react";
import { CountUp } from "../../../components/CountUp";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { vars } from "../bits";
import { useMonitor } from "../context";
import type { MonitorTexts } from "../texts";
import type { Stats } from "../types";

const SPARK_W = 76;
const SPARK_H = 26;

/** The line of a series of counts, as the old spark() drew it (76×26, one decimal); null for fewer than two points. */
export function sparkLine(series: { n: number }[]): string | null {
  const vals = series.map((b) => Number(b.n) || 0);
  const n = vals.length;
  if (n < 2) return null;
  const max = Math.max(1, ...vals);
  return vals.map((v, i) => {
    const x = (i / (n - 1)) * SPARK_W;
    const y = SPARK_H - 2 - (v / max) * (SPARK_H - 4);
    return `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`;
  }).join("");
}

function Spark({ series }: { series: { n: number }[] }) {
  const line = sparkLine(series);
  if (!line) return null;
  return (
    <svg className="spark" viewBox={`0 0 ${SPARK_W} ${SPARK_H}`} aria-hidden="true">
      <path className="area" d={`${line}L${SPARK_W},${SPARK_H}L0,${SPARK_H}Z`} />
      <path className="line" d={line} />
    </svg>
  );
}

/** "▲ 40% vs yesterday", "same as yesterday", "▲ vs yesterday" (nothing before), nothing when both are 0. */
export function Delta({ cur, prev, today, t }: { cur: number; prev: number | null; today: boolean; t: MonitorTexts }): ReactNode {
  if (!prev && !cur) return null;
  const which = today ? t.prevToday : t.prevRange;
  const vs = ` ${fill(t.vsPrev, { p: which })}`;
  if (!prev) return <><span className="up">▲</span>{vs}</>;
  const pct = Math.round(((cur - prev) / prev) * 100);
  if (pct === 0) return fill(t.noChange, { p: which });
  return <><span className={pct > 0 ? "up" : "down"}>{`${pct > 0 ? "▲" : "▼"} ${Math.abs(pct)}%`}</span>{vs}</>;
}

function Skeletons() {
  return (
    <>
      {Array.from({ length: 6 }, (_, i) => (
        <div className="kpi skel" key={i}><span className="sk" /><span className="sk big" /><span className="sk" /></div>
      ))}
    </>
  );
}

export function Kpis() {
  const { stats } = useMonitor();
  return <div className="kpis" id="kpis">{stats ? <Tiles s={stats} /> : <Skeletons />}</div>;
}

function Tiles({ s }: { s: Stats }) {
  const { t, f, meta, route, filter } = useMonitor();
  const members = meta ? Object.keys(meta.people || {}).length : 0;
  const answeredPct = s.questions ? Math.round((s.answered / s.questions) * 100) : null;
  const sub = meta?.provider === "claude-code";
  const used = s.budget ? Math.min(100, (s.spent_today / s.budget) * 100) : 0;
  const today = (s.range || route.range) === "today";        // the numbers' own range (they may lag a range click)
  return (
    <>
      <div className="kpi">
        <span className="label"><Icon name="chat" className="i sm" />{t.kQuestions}</span>
        <span className="value"><CountUp text={f.num(s.questions)} /></span>
        <span className="sub"><Delta cur={s.questions} prev={s.prev_questions} today={today} t={t} /></span>
        <Spark series={s.series || []} />
      </div>
      <div className="kpi">
        <span className="label"><Icon name="people" className="i sm" />{t.kPeople}</span>
        <span className="value"><CountUp text={f.num(s.people)} />{members ? <small>{`/ ${members}`}</small> : null}</span>
        <span className="sub">
          {members ? fill(t.ofMembers, { n: members }) : <Delta cur={s.people} prev={s.prev_people} today={today} t={t} />}
        </span>
      </div>
      <div className="kpi">
        <span className="label"><Icon name="clock" className="i sm" />{t.kTime}</span>
        <span className="value"><CountUp text={s.p50 === null ? "—" : f.dur(s.p50)} /></span>
        <span className="sub">{s.p90 === null ? t.noAnswers : fill(t.p90, { s: f.dur(s.p90) })}</span>
      </div>
      <div className="kpi">
        <span className="label"><Icon name="check" className="i sm" />{t.kAnswered}</span>
        <span className="value"><CountUp text={answeredPct === null ? "—" : `${answeredPct}%`} /></span>
        <span className="sub">{fill(t.failedRefused, { f: s.failed, r: s.refused })}</span>
      </div>
      <button type="button" className={s.flagged ? "kpi alert" : "kpi"} data-filter="status" data-value="flagged"
              onClick={() => filter("status", "flagged")}>
        <span className="label"><Icon name="flag" className="i sm" />{t.kFlagged}</span>
        <span className="value"><CountUp text={f.num(s.flagged)} /></span>
        <span className="sub">{s.flagged ? t.flaggedSub : t.allClear}</span>
      </button>
      <div className="kpi">
        <span className="label"><Icon name="coin" className="i sm" />{sub ? t.subscription : t.kSpend}</span>
        <span className="value"><CountUp text={sub ? "—" : f.money(s.spent_today)} /></span>
        <span className="sub">{sub ? t.subNote : fill(t.budgetOf, { b: s.budget })}</span>
        {!sub && (
          <div className={used > 95 ? "meter over" : used > 75 ? "meter hot" : "meter"}>
            <i style={vars({ w: used.toFixed(1) })} />
          </div>
        )}
      </div>
    </>
  );
}
