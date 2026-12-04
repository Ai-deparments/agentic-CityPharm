/* "Questions over time": a column per hour (today) or day, the failed or refused part in red over it, the count on
   hover (#tip). Drawn as wide as its box: measured when an answer arrives, when the view is shown again and when the
   language changes (the old page drew it again then), and 150 ms after the window stops changing size while the
   view is shown (between, the drawing scales). Laid out again only then, not on the stream's events. */
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { fill, type Lang } from "../../../lib/i18n";
import type { Monitor } from "../context";
import type { MonitorTexts } from "../texts";
import { AXIS, type Bucket, CHART_H, layoutChart } from "./insights";

interface ChartProps {
  series: Bucket[];
  unit: "hour" | "day";
  active: boolean;
  t: MonitorTexts;
  f: Monitor["f"];
  /** Measured again when it changes, as the old page drew the chart again. */
  lang: Lang;
}

export const ActivityChart = memo(function ActivityChart({ series, unit, active, t, f, lang }: ChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState<number | null>(null);
  const measure = useCallback(() => setWidth(Math.max(280, box.current?.clientWidth || 600)), []);

  useLayoutEffect(() => {
    if (active) measure();
    else setWidth((w) => w ?? 600);                      // an answer that lands while hidden: drawn 600 wide for now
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

  const chart = useMemo(() => (width === null ? null : layoutChart(series, width)), [series, width]);
  return (
    <div id="chart" ref={box}>
      {chart && (
        <svg className="chart" viewBox={`0 0 ${chart.w} ${CHART_H}`} role="img" aria-label={t.activity}>
          {chart.ticks.map(({ v, y }) => [
            <line key={`g${v}`} className="grid" x1={AXIS.left} x2={chart.w} y1={y} y2={y} />,
            <text key={`t${v}`} className="axis" x={AXIS.labelX} y={y + 3.5} textAnchor="end">{f.num(v)}</text>,
          ])}
          {chart.columns.map((c, i) => {
            const b = series[i];
            const label = unit === "hour" ? b.key : f.keyLabel(b.key);
            const tip = `${label} · ${fill(t.tipQuestions, { n: b.n })}${b.bad ? ` · ${fill(t.tipBad, { n: b.bad })}` : ""}`;
            return (
              <g key={c.key} className="col" data-tip={tip}>
                <rect className="hit" x={c.hit.x} y={c.hit.y} width={c.hit.width} height={c.hit.height} />
                {c.bar && <rect className="bar" x={c.x} y={c.bar.y} width={c.bw} height={c.bar.height} rx={c.rx} />}
                {c.bad && <rect className="bar bad" x={c.x} y={c.bad.y} width={c.bw} height={c.bad.height} rx={c.rx} />}
                {c.label && (
                  <text className="axis" x={c.x + c.bw / 2} y={AXIS.labelY} textAnchor="middle">
                    {unit === "hour" ? b.key.slice(0, 2) : label}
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
