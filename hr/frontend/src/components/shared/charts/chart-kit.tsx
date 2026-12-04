import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/cn";

/** Series colours measured from the reference (DESIGN_SYSTEM.md §2.1). */
export const CHART_COLORS = {
  green: "#27A174",
  yellow: "#FFCF24",
  blue: "#3576EF",
  violet: "#8C61FC",
  teal: "#2BD5BE",
  orange: "#FC964B",
  red: "#E03137",
  navy: "#121828",
  track: "var(--color-subtle)",
  grid: "var(--color-line)",
  axis: "var(--color-ink-2)",
} as const;

/** Default order when a series has no explicit colour. */
export const CHART_PALETTE: readonly string[] = [
  CHART_COLORS.green,
  CHART_COLORS.yellow,
  CHART_COLORS.blue,
  CHART_COLORS.violet,
  CHART_COLORS.teal,
  CHART_COLORS.orange,
];

export const CHART_ANIMATION = { duration: 600, easing: "ease-out" } as const;

export const AXIS_TICK = { fill: "var(--color-ink-2)", fontSize: 12, fontWeight: 500 } as const;

export interface ChartTooltipRow {
  color?: string;
  label?: ReactNode;
  value: ReactNode;
}

export interface ChartTooltipProps {
  title?: ReactNode;
  rows: readonly ChartTooltipRow[];
  className?: string;
}

/** White rounded tooltip card: bold title, then dot + value rows. Shared by every chart. */
export function ChartTooltip({ title, rows, className }: ChartTooltipProps) {
  return (
    <div className={cn("pointer-events-none min-w-[72px] rounded-sm bg-surface px-3 py-2 shadow-popover", className)}>
      {title !== undefined && title !== "" ? <p className="text-[11px] font-bold leading-4 text-ink">{title}</p> : null}
      <ul className={cn("flex flex-col gap-1", title !== undefined && title !== "" && "mt-1")}>
        {rows.map((row, index) => (
          <li key={index} className="flex items-center gap-1.5 text-[11px] font-semibold leading-4 text-ink-2">
            {row.color ? <span className="size-1.5 shrink-0 rounded-full" style={{ background: row.color }} /> : null}
            {row.label ? <span className="font-medium">{row.label}</span> : null}
            <span className={cn("tabular-nums", row.label ? "ml-auto pl-3 text-ink" : "")}>{row.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export interface ChartLegendItem {
  label: ReactNode;
  color: string;
  /** Bold value (count or percentage). */
  value?: ReactNode;
}

export interface ChartLegendProps extends HTMLAttributes<HTMLUListElement> {
  items: readonly ChartLegendItem[];
  /** inline = one row of dots (line chart header, donut without centre) · list = rows with right-aligned bold values (donut with centre) */
  layout?: "inline" | "list";
  /** Index to emphasise (pair with `onHover` and DonutChart's `activeIndex`). */
  activeIndex?: number | null;
  onHover?: (index: number | null) => void;
}

export function ChartLegend({ items, layout = "inline", activeIndex = null, onHover, className, ...props }: ChartLegendProps) {
  return (
    <ul
      className={cn(layout === "inline" ? "flex flex-wrap items-center gap-x-6 gap-y-2" : "flex flex-col gap-3.5", className)}
      onMouseLeave={onHover ? () => onHover(null) : undefined}
      {...props}
    >
      {items.map((item, index) => (
        <li
          key={index}
          onMouseEnter={onHover ? () => onHover(index) : undefined}
          className={cn(
            "flex items-center gap-2.5 text-xs font-medium transition-opacity duration-150 ease-out",
            layout === "list" && "justify-between gap-4",
            activeIndex !== null && activeIndex !== index && "opacity-45",
          )}
        >
          <span className="flex min-w-0 items-center gap-2.5">
            <span className="size-2 shrink-0 rounded-full" style={{ background: item.color }} />
            <span className={cn("truncate", layout === "list" || item.value !== undefined ? "text-ink-2" : "font-semibold text-ink")}>{item.label}</span>
          </span>
          {item.value !== undefined ? <span className={cn("font-bold tabular-nums text-ink", layout === "inline" ? "text-sm" : "text-xs")}>{item.value}</span> : null}
        </li>
      ))}
    </ul>
  );
}

/** Honour `prefers-reduced-motion` for Recharts entrance animations. */
export const chartAnimationActive = () =>
  typeof window === "undefined" || !window.matchMedia || !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
