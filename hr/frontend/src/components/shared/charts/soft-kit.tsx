// Soft charts (owner 26.11: «chiroyli, yumshoq, silliq grafiklar»): monotone curves, rounded bar ends, a flat pale fill
// under a line (no gradients, no glows), a hover tooltip on every mark, and a one-time draw-in when the chart scrolls
// into view — none of it under prefers-reduced-motion. Numbers arrive counted by the server; here they only become
// geometry and the axis' short labels.
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { format, parseISO } from "date-fns";
import { ru as ruLocale, uz as uzLocale } from "date-fns/locale";
import { cn } from "@/lib/cn";
import { formatInteger } from "@/lib/format";
import { useLocaleStore } from "@/i18n";
import { AXIS_TICK, ChartTooltip, type ChartTooltipRow } from "./chart-kit";

/** Semantic chart colours: theme tokens, so light and dark each get their own validated step. */
export const SOFT = {
  brand: "var(--hr-brand)",
  ok: "var(--chart-ok)",
  okQuiet: "var(--chart-ok-quiet)",
  warn: "var(--chart-warn)",
  bad: "var(--chart-bad)",
  none: "var(--chart-none)",
  muted: "var(--chart-muted)",
  track: "var(--chart-track)",
  grid: "var(--hr-line-2)",
} as const;

/** Categorical order for things with no meaning of their own (sources, branches): fixed, never cycled past 6. */
export const SOFT_CATEGORICAL = ["var(--chart-c1)", "var(--chart-c2)", "var(--chart-c3)", "var(--chart-c4)", "var(--chart-c5)", "var(--chart-c6)"] as const;

export const EASE_OUT = "cubic-bezier(0.23, 1, 0.32, 1)";

export function useReducedMotion(): boolean {
  const query = "(prefers-reduced-motion: reduce)";
  const [reduced, setReduced] = useState(() => typeof window !== "undefined" && !!window.matchMedia?.(query).matches);
  useEffect(() => {
    const mq = window.matchMedia?.(query);
    if (!mq) return;
    const on = () => setReduced(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return reduced;
}

/** True once the element has come into view (then stays true): charts draw in the first time they are seen. */
export function useInView<T extends Element>(margin = "0px 0px -40px 0px") {
  const ref = useRef<T | null>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const node = ref.current;
    if (!node || seen) return;
    if (typeof IntersectionObserver === "undefined") {
      setSeen(true);
      return;
    }
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        setSeen(true);
        io.disconnect();
      }
    }, { rootMargin: margin });
    io.observe(node);
    return () => io.disconnect();
  }, [seen, margin]);
  return [ref, seen] as const;
}

const dateLocale = () => (useLocaleStore.getState().locale === "ru" ? ruLocale : uzLocale);
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** "Noy" / "нояб." from an ISO month start, in the page's language. */
export const monthShort = (iso: string) => cap(format(parseISO(iso), "LLL", { locale: dateLocale() }).replace(/\.$/, ""));
/** "Noyabr 2026" / "Ноябрь 2026". */
export const monthLong = (iso: string) => cap(format(parseISO(iso), "LLLL yyyy", { locale: dateLocale() }));
/** "26" (axis) and "26 noyabr, chorshanba" (tooltip). */
export const dayShort = (iso: string) => format(parseISO(iso), "d");
export const dayLong = (iso: string) => format(parseISO(iso), "d MMMM, EEEE", { locale: dateLocale() });

/** Axis-size numbers: 1 416 312 859 → "1,4 mlrd", 830 000 000 → "830 mln", 12 500 → "12,5 ming". Labels only. */
export function compactNumber(value: number): string {
  const ru = useLocaleStore.getState().locale === "ru";
  const steps: [number, string, string][] = [[1e9, "mlrd", "млрд"], [1e6, "mln", "млн"], [1e3, "ming", "тыс."]];
  for (const [size, uz, r] of steps) {
    if (Math.abs(value) >= size) {
      const n = value / size;
      const text = (Math.abs(n) >= 100 ? Math.round(n).toString() : n.toFixed(1).replace(/\.0$/, "")).replace(".", ",");
      return `${text} ${ru ? r : uz}`;
    }
  }
  return formatInteger(value);
}

export interface SoftSeries {
  key: string;
  label: string;
  color: string;
}

interface CommonProps {
  data: readonly Record<string, string | number | null>[];
  xKey: string;
  height?: number;
  xTick?: (value: string) => string;
  tooltipTitle?: (row: Record<string, string | number | null>) => ReactNode;
  /** Extra tooltip rows (values that are not drawn, e.g. joined/left under the headcount line). */
  tooltipExtra?: (row: Record<string, string | number | null>) => ChartTooltipRow[];
  valueFormat?: (value: number) => string;
  yTick?: (value: number) => string;
  className?: string;
  ariaLabel: string;
}

/** Room for the y axis' longest label ("1,4 mlrd" needs more than "24"). */
function axisWidth(data: CommonProps["data"], keys: string[], fmt: (v: number) => string, stacked = false): number {
  let top = 0;
  for (const row of data) {
    const vals = keys.map((k) => Number(row[k] ?? 0));
    top = Math.max(top, stacked ? vals.reduce((a, b) => a + b, 0) : Math.max(0, ...vals));
  }
  return Math.max(36, Math.ceil(fmt(top * 1.1).length * 7 + 14));
}

function Frame({ height, children, ariaLabel, className }: { height: number; children: (on: boolean) => ReactNode; ariaLabel: string; className?: string }) {
  const [ref, seen] = useInView<HTMLDivElement>();
  return (
    <div ref={ref} role="img" aria-label={ariaLabel} className={cn("w-full min-w-0", className)} style={{ height }}>
      {seen ? children(true) : null}
    </div>
  );
}

const tipFor = (series: readonly SoftSeries[], props: CommonProps) =>
  function Tip({ active, payload }: { active?: boolean; payload?: readonly { payload?: Record<string, string | number | null> }[] }) {
    const row = active ? payload?.[0]?.payload : undefined;
    if (!row) return null;
    const fmt = props.valueFormat ?? formatInteger;
    const rows: ChartTooltipRow[] = series.map((s) => ({ color: s.color, label: s.label, value: fmt(Number(row[s.key] ?? 0)) }));
    return <ChartTooltip title={props.tooltipTitle ? props.tooltipTitle(row) : String(row[props.xKey] ?? "")} rows={[...rows, ...(props.tooltipExtra?.(row) ?? [])]} />;
  };

/** Monotone line(s) over a flat pale fill; crosshair + tooltip on hover. One y axis, always. */
export function SoftAreaChart({ series, ...props }: CommonProps & { series: readonly SoftSeries[] }) {
  const reduced = useReducedMotion();
  const { data, xKey, height = 240, xTick, yTick = compactNumber, className, ariaLabel } = props;
  const Tip = tipFor(series, props);
  return (
    <Frame height={height} ariaLabel={ariaLabel} className={className}>
      {() => (
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <AreaChart data={data as Record<string, string | number | null>[]} margin={{ top: 10, right: 6, bottom: 0, left: 0 }} accessibilityLayer={false}>
            <CartesianGrid vertical={false} stroke={SOFT.grid} strokeDasharray="0" />
            <XAxis dataKey={xKey} axisLine={false} tickLine={false} tick={AXIS_TICK} tickMargin={10} height={30} interval="preserveStartEnd" minTickGap={14} tickFormatter={(v: string) => (xTick ? xTick(v) : v)} />
            <YAxis axisLine={false} tickLine={false} tick={AXIS_TICK} tickMargin={8} width={axisWidth(data, series.map((s) => s.key), yTick)} allowDecimals={false} tickFormatter={(v: number) => yTick(v)} />
            <Tooltip isAnimationActive={false} cursor={{ stroke: "var(--hr-line-strong)", strokeWidth: 1, strokeDasharray: "3 3" }} wrapperStyle={{ outline: "none", zIndex: 5 }} content={<Tip />} />
            {series.map((s) => (
              <Area
                key={s.key}
                type="monotone"
                dataKey={s.key}
                name={s.label}
                stroke={s.color}
                strokeWidth={2.25}
                strokeLinecap="round"
                fill={s.color}
                fillOpacity={0.09}
                dot={false}
                activeDot={{ r: 4.5, fill: s.color, stroke: "var(--hr-surface)", strokeWidth: 2 }}
                isAnimationActive={!reduced}
                animationDuration={900}
                animationEasing="ease-out"
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      )}
    </Frame>
  );
}

/** Rounded bars (stacked when several series), 2 px gaps between stacked parts; tooltip per bar. `colorOf` paints one
 * bar differently (e.g. a payroll month not closed yet). */
export function SoftBarChart({
  series, stacked = true, colorOf, maxBarSize = 28, ...props
}: CommonProps & { series: readonly SoftSeries[]; stacked?: boolean; colorOf?: (row: Record<string, string | number | null>, s: SoftSeries) => string | undefined; maxBarSize?: number }) {
  const reduced = useReducedMotion();
  const { data, xKey, height = 220, xTick, yTick = compactNumber, className, ariaLabel } = props;
  const Tip = tipFor(series, props);
  const last = series.length - 1;
  return (
    <Frame height={height} ariaLabel={ariaLabel} className={className}>
      {() => (
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <BarChart data={data as Record<string, string | number | null>[]} margin={{ top: 10, right: 6, bottom: 0, left: 0 }} barCategoryGap="22%" accessibilityLayer={false}>
            <CartesianGrid vertical={false} stroke={SOFT.grid} />
            <XAxis dataKey={xKey} axisLine={false} tickLine={false} tick={AXIS_TICK} tickMargin={10} height={30} interval="preserveStartEnd" minTickGap={8} tickFormatter={(v: string) => (xTick ? xTick(v) : v)} />
            <YAxis axisLine={false} tickLine={false} tick={AXIS_TICK} tickMargin={8} width={axisWidth(data, series.map((s) => s.key), yTick, stacked)} allowDecimals={false} tickFormatter={(v: number) => yTick(v)} />
            <Tooltip isAnimationActive={false} cursor={{ fill: "var(--hr-subtle)", radius: 8 } as object} wrapperStyle={{ outline: "none", zIndex: 5 }} content={<Tip />} />
            {series.map((s, i) => (
              <Bar
                key={s.key}
                dataKey={s.key}
                name={s.label}
                stackId={stacked ? "a" : undefined}
                fill={s.color}
                radius={!stacked || i === last ? [6, 6, 2, 2] : [2, 2, 2, 2]}
                stroke="var(--hr-surface)"
                strokeWidth={stacked && series.length > 1 ? 1 : 0}
                maxBarSize={maxBarSize}
                isAnimationActive={!reduced}
                animationDuration={700}
                animationBegin={i * 80}
                animationEasing="ease-out"
              >
                {colorOf ? data.map((row, idx) => <Cell key={idx} fill={colorOf(row, s) ?? s.color} />) : null}
              </Bar>
            ))}
          </BarChart>
        </ResponsiveContainer>
      )}
    </Frame>
  );
}

export interface BarListPart {
  key: string;
  label: string;
  value: number;
  color: string;
}

export interface BarListRow {
  id: string;
  label: ReactNode;
  /** The number at the right (already the server's). */
  value: ReactNode;
  /** One bar (value + colour) or several stacked parts. */
  parts: BarListPart[];
  /** Small grey line under the label. */
  hint?: ReactNode;
  href?: string;
}

/** Horizontal rows: label, value at the right, a soft pill track with the bar (or stacked parts) drawn in from the left
 * when the list comes into view. Lengths are relative to `max` (default the largest row). */
export function BarList({ rows, max, className, ariaLabel, valueWidth = "auto" }: { rows: BarListRow[]; max?: number; className?: string; ariaLabel: string; valueWidth?: string }) {
  const [ref, seen] = useInView<HTMLUListElement>();
  const reduced = useReducedMotion();
  const [tip, setTip] = useState<{ row: BarListRow; x: number; y: number } | null>(null);
  const top = max ?? Math.max(1, ...rows.map((r) => r.parts.reduce((s, p) => s + p.value, 0)));
  return (
    <div className="relative">
      <ul ref={ref} aria-label={ariaLabel} className={cn("flex flex-col gap-3.5", className)} onMouseLeave={() => setTip(null)}>
        {rows.map((row, index) => {
          const sum = row.parts.reduce((s, p) => s + p.value, 0);
          const style: CSSProperties = reduced
            ? {}
            : { clipPath: seen ? "inset(0 0 0 0 round 999px)" : "inset(0 100% 0 0 round 999px)", transition: `clip-path 800ms ${EASE_OUT} ${Math.min(index, 10) * 45}ms` };
          return (
            <li
              key={row.id}
              className="group min-w-0"
              onMouseMove={(e) => {
                const box = (e.currentTarget.parentElement as HTMLElement).getBoundingClientRect();
                setTip({ row, x: e.clientX - box.left, y: e.clientY - box.top });
              }}
            >
              <div className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 truncate text-sm font-medium text-ink" title={typeof row.label === "string" ? row.label : undefined}>{row.label}</span>
                <span className="shrink-0 text-sm font-semibold tabular-nums text-ink" style={{ minWidth: valueWidth, textAlign: "right" }}>{row.value}</span>
              </div>
              {row.hint ? <p className="truncate text-xs text-ink-3">{row.hint}</p> : null}
              <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full" style={{ background: SOFT.track }}>
                <div className="flex h-full gap-[2px]" style={{ width: `${(sum / top) * 100}%`, ...style }}>
                  {row.parts.filter((p) => p.value > 0).map((p) => (
                    <span key={p.key} className="h-full rounded-full transition-opacity duration-150 group-hover:opacity-90" style={{ flexGrow: p.value, flexBasis: 0, background: p.color, minWidth: 4 }} />
                  ))}
                </div>
              </div>
            </li>
          );
        })}
      </ul>
      {tip && tip.row.parts.length > 1 ? (
        <div className="pointer-events-none absolute z-10" style={{ left: Math.max(0, tip.x + 12), top: tip.y + 12 }}>
          <ChartTooltip title={tip.row.label} rows={tip.row.parts.map((p) => ({ color: p.color, label: p.label, value: formatInteger(p.value) }))} />
        </div>
      ) : null}
    </div>
  );
}

export interface DistributionItem {
  key: string;
  label: string;
  value: number;
  color: string;
}

/** One soft bar split into parts (2 px gaps, rounded ends) with a legend under it: label · count · share. */
export function DistributionBar({ items, ariaLabel, className, legend = true }: { items: DistributionItem[]; ariaLabel: string; className?: string; legend?: boolean }) {
  const [ref, seen] = useInView<HTMLDivElement>();
  const reduced = useReducedMotion();
  const [active, setActive] = useState<string | null>(null);
  const total = items.reduce((s, i) => s + i.value, 0);
  const shown = items.filter((i) => i.value > 0);
  return (
    <div ref={ref} className={className}>
      <div role="img" aria-label={ariaLabel} className="flex h-3 w-full gap-[2px] overflow-hidden rounded-full" style={{ background: total ? undefined : SOFT.track }}>
        {shown.map((i, index) => (
          <span
            key={i.key}
            onMouseEnter={() => setActive(i.key)}
            onMouseLeave={() => setActive(null)}
            className="h-full rounded-full"
            style={{
              flexGrow: i.value, flexBasis: 0, minWidth: 6, background: i.color,
              opacity: active && active !== i.key ? 0.4 : 1,
              transform: reduced || seen ? "scaleX(1)" : "scaleX(0.001)", transformOrigin: "left",
              transition: reduced ? "opacity 150ms ease" : `transform 700ms ${EASE_OUT} ${index * 60}ms, opacity 150ms ease`,
            }}
          />
        ))}
      </div>
      {legend ? (
        <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-2" onMouseLeave={() => setActive(null)}>
          {(shown.length ? shown : items).map((i) => (
            <li key={i.key} onMouseEnter={() => setActive(i.key)} className={cn("flex items-center gap-2 text-sm text-ink-2 transition-opacity duration-150", active && active !== i.key && "opacity-50")}>
              <span className="size-2.5 shrink-0 rounded-full" style={{ background: i.color }} aria-hidden />
              <span>{i.label}</span>
              <b className="font-semibold tabular-nums text-ink">{formatInteger(i.value)}</b>
              {total ? <span className="text-xs tabular-nums text-ink-3">{Math.round((i.value / total) * 100)}%</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
