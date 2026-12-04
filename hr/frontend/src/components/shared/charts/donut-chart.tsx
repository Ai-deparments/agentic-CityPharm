import { useMemo, useState, type ReactNode } from "react";
import { Cell, Pie, PieChart, Tooltip } from "recharts";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import { formatNumber } from "@/lib/format";
import { CHART_ANIMATION, CHART_PALETTE, ChartTooltip, chartAnimationActive } from "./chart-kit";

export interface DonutDatum {
  name: string;
  value: number;
  /** Defaults to the next colour of `CHART_PALETTE`. */
  color?: string;
}

export interface DonutChartProps {
  data: readonly DonutDatum[];
  /** Outer diameter in px. Default 200. */
  size?: number;
  /** Ring thickness in px. Default 26 (frame 15). Use ~size × 0.27 for the thick ring of frame 98. */
  thickness?: number;
  /** Gap between segments in degrees. Default 5. */
  gap?: number;
  /** Rounded segment ends. Default true. */
  rounded?: boolean;
  /** Big number in the middle. */
  centerValue?: ReactNode;
  /** Small caption under it. */
  centerLabel?: ReactNode;
  /** Controlled hover emphasis (to sync with a `ChartLegend`). */
  activeIndex?: number | null;
  onActiveIndexChange?: (index: number | null) => void;
  /** Formats values in the tooltip. Default: locale number. */
  valueFormatter?: (value: number, datum: DonutDatum) => ReactNode;
  showTooltip?: boolean;
  className?: string;
  "aria-label"?: string;
}

/** Donut with separated, rounded segments, optional centre total, hover emphasis and a one-time sweep animation. */
export function DonutChart({
  data,
  size = 200,
  thickness = 26,
  gap = 5,
  rounded = true,
  centerValue,
  centerLabel,
  activeIndex,
  onActiveIndexChange,
  valueFormatter = (value) => formatNumber(value),
  showTooltip = true,
  className,
  ...aria
}: DonutChartProps) {
  const [innerActive, setInnerActive] = useState<number | null>(null);
  const active = activeIndex !== undefined ? activeIndex : innerActive;
  const setActive = (index: number | null) => {
    setInnerActive(index);
    onActiveIndexChange?.(index);
  };

  const segments = useMemo(
    () => data.map((datum, index) => ({ ...datum, color: datum.color ?? CHART_PALETTE[index % CHART_PALETTE.length] })),
    [data],
  );
  const visible = segments.filter((segment) => segment.value > 0);
  const total = segments.reduce((sum, segment) => sum + segment.value, 0);
  const outer = size / 2 - 6;
  const inner = Math.max(0, outer - thickness);
  const summary = aria["aria-label"] ?? t("components.chart.donut", { items: segments.map((segment) => `${segment.name} ${segment.value}`).join(", ") });

  return (
    <div role="img" aria-label={summary} className={cn("relative shrink-0", className)} style={{ width: size, height: size }}>
      {total <= 0 ? (
        <div className="absolute rounded-full border-solid border-disabled" style={{ inset: 6, borderWidth: thickness }} />
      ) : (
        <PieChart width={size} height={size} margin={{ top: 0, right: 0, bottom: 0, left: 0 }} accessibilityLayer={false}>
          <Pie
            data={visible}
            dataKey="value"
            nameKey="name"
            cx="50%"
            cy="50%"
            innerRadius={inner}
            outerRadius={outer}
            startAngle={90}
            endAngle={-270}
            paddingAngle={visible.length > 1 ? gap : 0}
            cornerRadius={rounded ? Math.min(thickness / 2, 10) : 0}
            stroke="none"
            isAnimationActive={chartAnimationActive()}
            animationDuration={CHART_ANIMATION.duration}
            animationEasing={CHART_ANIMATION.easing}
            onMouseEnter={(_, index) => setActive(segments.findIndex((segment) => segment.name === visible[index]?.name))}
            onMouseLeave={() => setActive(null)}
          >
            {visible.map((segment) => {
              const index = segments.findIndex((item) => item.name === segment.name);
              const emphasised = active === index;
              return (
                <Cell
                  key={segment.name}
                  fill={segment.color}
                  style={{
                    outline: "none",
                    opacity: active === null || emphasised ? 1 : 0.4,
                    filter: "none",
                    transition: "opacity 150ms ease-out, filter 150ms ease-out",
                  }}
                />
              );
            })}
          </Pie>
          {showTooltip ? (
            <Tooltip
              isAnimationActive={false}
              wrapperStyle={{ outline: "none", zIndex: 5 }}
              content={({ active: shown, payload }) => {
                const entry = shown ? payload[0] : undefined;
                const datum = entry ? segments.find((segment) => segment.name === entry.name) : undefined;
                if (!datum) return null;
                const share = total > 0 ? ` · ${Math.round((datum.value / total) * 100)}%` : "";
                return <ChartTooltip title={datum.name} rows={[{ color: datum.color, value: <>{valueFormatter(datum.value, datum)}{share}</> }]} />;
              }}
            />
          ) : null}
        </PieChart>
      )}
      {centerValue !== undefined || centerLabel ? (
        <div className="pointer-events-none absolute inset-0 grid place-items-center">
          <div className="text-center">
            {centerValue !== undefined ? <p className="text-2xl font-bold leading-7 tabular-nums text-ink">{centerValue}</p> : null}
            {centerLabel ? <p className="mt-0.5 text-[11px] font-medium text-ink-3">{centerLabel}</p> : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
