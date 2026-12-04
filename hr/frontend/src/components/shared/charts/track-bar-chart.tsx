import type { ReactElement, ReactNode } from "react";
import { Bar, BarChart, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import { AXIS_TICK, CHART_ANIMATION, CHART_COLORS, ChartTooltip, chartAnimationActive } from "./chart-kit";

export interface TrackBarDatum {
  /** Category label on the x axis, e.g. "02/2023". */
  label: string;
  value: number | null;
}

export interface TrackBarChartProps {
  data: readonly TrackBarDatum[];
  /** Chart height in px. Default 420. */
  height?: number;
  color?: string;
  /** Upper bound of the y axis. Default: auto (rounded up). */
  max?: number;
  yTicks?: readonly number[];
  /** Formats y-axis ticks, e.g. `(v) => `${v}%``. */
  yTickFormatter?: (value: number) => string;
  /** Formats the value tab on each bar and the tooltip value. */
  valueFormatter?: (value: number) => string;
  /** Hide the white value tab at the top of each bar. */
  hideValueLabels?: boolean;
  /** Extra tooltip rows or a different title. Default: category label + value. */
  tooltipTitle?: (datum: TrackBarDatum) => ReactNode;
  className?: string;
  "aria-label"?: string;
}

interface TabProps {
  x?: number | string;
  y?: number | string;
  width?: number | string;
  height?: number | string;
  value?: number | string | boolean | null;
}

/** Bars on pale full-height rounded tracks, with a white value tab at the top of each bar (frames 101, 103, 104). */
export function TrackBarChart({
  data,
  height = 420,
  color = CHART_COLORS.green,
  max,
  yTicks,
  yTickFormatter = (value) => String(value),
  valueFormatter = (value) => String(value),
  hideValueLabels = false,
  tooltipTitle,
  className,
  ...aria
}: TrackBarChartProps) {
  const animate = chartAnimationActive();
  // Fixed upper bound so every category (also the empty ones) gets a full-height track.
  const highest = data.reduce((top, datum) => Math.max(top, datum.value ?? 0), 0);
  const step = highest <= 0 ? 1 : 10 ** Math.floor(Math.log10(highest));
  const top = max ?? (yTicks?.length ? Math.max(...yTicks) : Math.max(step, Math.ceil(highest / step) * step));
  const rows = data.map((datum) => ({ ...datum, track: top }));

  const renderTab = ({ x, y, width, height: barHeight, value }: TabProps): ReactElement | null => {
    const numeric = typeof value === "number" ? value : Number(value);
    if (!Number.isFinite(numeric) || numeric <= 0) return null;
    const text = valueFormatter(numeric);
    const barX = Number(x);
    const barY = Number(y);
    const barWidth = Number(width);
    const tabWidth = Math.min(Math.max(text.length * 6.200 + 14, 30), Math.max(barWidth - 8, 30));
    // Tall bars carry the tab just below their rounded top (frame 101: the corners stay visible around the
    // tab); short bars get it above so the value is never clipped.
    const inside = Number(barHeight) >= 32;
    const tabY = inside ? barY + 6 : barY - 22;
    return (
      <g pointerEvents="none">
        <rect x={barX + barWidth / 2 - tabWidth / 2} y={tabY} width={tabWidth} height={18} rx={6} fill="var(--color-surface)" />
        <text x={barX + barWidth / 2} y={tabY + 12.500} textAnchor="middle" fontSize={10} fontWeight={700} fill="var(--color-ink)">
          {text}
        </text>
      </g>
    );
  };

  return (
    <div role="img" aria-label={aria["aria-label"] ?? t("components.chart.bar")} className={cn("w-full min-w-0", className)} style={{ height }}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <BarChart data={rows} margin={{ top: 8, right: 0, bottom: 0, left: 0 }} barCategoryGap="14%" accessibilityLayer={false}>
          <XAxis dataKey="label" axisLine={false} tickLine={false} tick={AXIS_TICK} tickMargin={16} height={48} interval={0} />
          <XAxis xAxisId="track" dataKey="label" hide />
          <YAxis
            axisLine={false}
            tickLine={false}
            tick={AXIS_TICK}
            tickMargin={12}
            width={48}
            tickFormatter={(value: number) => yTickFormatter(value)}
            domain={[0, top]}
            ticks={yTicks ? [...yTicks] : undefined}
          />
          <Tooltip
            isAnimationActive={false}
            cursor={false}
            wrapperStyle={{ outline: "none", zIndex: 5 }}
            content={({ active, payload }) => {
              const datum = active ? data.find((item) => item.label === payload[0]?.payload?.label) : undefined;
              if (!datum || datum.value === null) return null;
              return <ChartTooltip title={tooltipTitle ? tooltipTitle(datum) : datum.label} rows={[{ color, value: valueFormatter(datum.value) }]} />;
            }}
          />
          <Bar xAxisId="track" dataKey="track" fill={CHART_COLORS.track} radius={8} maxBarSize={72} isAnimationActive={false} />
          <Bar
            dataKey="value"
            fill={color}
            radius={[8, 8, 0, 0]}
            maxBarSize={72}
            minPointSize={0}
            isAnimationActive={animate}
            animationDuration={CHART_ANIMATION.duration}
            animationEasing={CHART_ANIMATION.easing}
          >
            {hideValueLabels ? null : <LabelList dataKey="value" content={renderTab} />}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
