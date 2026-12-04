import type { ReactNode } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import { formatNumber } from "@/lib/format";
import { AXIS_TICK, CHART_ANIMATION, CHART_COLORS, CHART_PALETTE, ChartTooltip, chartAnimationActive } from "./chart-kit";

export interface LineSeries {
  /** Key of the numeric field in each data row. */
  key: string;
  label: string;
  color?: string;
}

export interface SmoothLineChartProps {
  /** Rows such as `{ month: "Jan", project: 42000, product: 40000 }`. */
  data: readonly Record<string, string | number | null>[];
  /** Field used for the x axis labels. */
  xKey: string;
  series: readonly LineSeries[];
  /** Chart height in px. Default 300. */
  height?: number;
  /** Formats y-axis ticks, e.g. `(v) => `${v / 1000}k``. */
  yTickFormatter?: (value: number) => string;
  /** Formats values in the tooltip. */
  valueFormatter?: (value: number, series: LineSeries) => ReactNode;
  /** Explicit y domain, e.g. `[30000, 60000]`. Default: auto. */
  yDomain?: readonly [number, number];
  yTicks?: readonly number[];
  className?: string;
  "aria-label"?: string;
}

/** Multi-series spline: 2.5 px strokes, no points, vertical grid lines only; hover shows a soft band, a dark dot and the tooltip. */
export function SmoothLineChart({
  data,
  xKey,
  series,
  height = 300,
  yTickFormatter = (value) => formatNumber(value),
  valueFormatter = (value) => formatNumber(value),
  yDomain,
  yTicks,
  className,
  ...aria
}: SmoothLineChartProps) {
  const lines = series.map((item, index) => ({ ...item, color: item.color ?? CHART_PALETTE[index % CHART_PALETTE.length] }));
  const animate = chartAnimationActive();
  return (
    <div role="img" aria-label={aria["aria-label"] ?? t("components.chart.line", { items: lines.map((line) => line.label).join(", ") })} className={cn("w-full min-w-0", className)} style={{ height }}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <LineChart data={data as Record<string, string | number | null>[]} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} accessibilityLayer={false}>
          <CartesianGrid horizontal={false} syncWithTicks stroke={CHART_COLORS.grid} strokeWidth={1} />
          <XAxis dataKey={xKey} axisLine={false} tickLine={false} tick={AXIS_TICK} tickMargin={14} height={40} padding={{ left: 8, right: 8 }} />
          <YAxis
            axisLine={false}
            tickLine={false}
            tick={AXIS_TICK}
            tickMargin={10}
            width={52}
            tickFormatter={(value: number) => yTickFormatter(value)}
            domain={yDomain ? [yDomain[0], yDomain[1]] : ["auto", "auto"]}
            ticks={yTicks ? [...yTicks] : undefined}
          />
          <Tooltip
            isAnimationActive={false}
            cursor={{ stroke: "var(--color-ink)", strokeOpacity: 0.045, strokeWidth: 44 }}
            wrapperStyle={{ outline: "none", zIndex: 5 }}
            content={({ active, payload, label }) => {
              if (!active || payload.length === 0) return null;
              return (
                <ChartTooltip
                  title={label}
                  rows={payload.map((entry) => {
                    const line = lines.find((item) => item.key === entry.dataKey);
                    const value = typeof entry.value === "number" ? entry.value : Number(entry.value);
                    return { color: line?.color, label: line?.label, value: line ? valueFormatter(value, line) : String(entry.value) };
                  })}
                />
              );
            }}
          />
          {lines.map((line) => (
            <Line
              key={line.key}
              type="monotone"
              dataKey={line.key}
              name={line.label}
              stroke={line.color}
              strokeWidth={2.5}
              strokeLinecap="round"
              dot={false}
              activeDot={{ r: 5, fill: "var(--color-ink)", stroke: "var(--color-surface)", strokeWidth: 2 }}
              connectNulls
              isAnimationActive={animate}
              animationDuration={CHART_ANIMATION.duration}
              animationEasing={CHART_ANIMATION.easing}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
