import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface KeyValueItem {
  label: ReactNode;
  /** Empty values render as "-". */
  value?: ReactNode;
  /** Make this pair span the full grid width (addresses, long text). */
  full?: boolean;
}

export interface KeyValueGridProps extends HTMLAttributes<HTMLDListElement> {
  items: readonly KeyValueItem[];
  /** Pairs per row. Default 2 (frame 23 "Personal Info"). */
  columns?: 1 | 2 | 3;
  /** Width of the label column in px. Default 156. */
  labelWidth?: number;
  /** row = label left, value right (default) · stack = label above value */
  layout?: "row" | "stack";
}

const COLUMNS = { 1: "grid-cols-1", 2: "grid-cols-1 md:grid-cols-2", 3: "grid-cols-1 md:grid-cols-3" } as const;

/** Read-only detail rows: muted label, dark semibold value. */
export function KeyValueGrid({ items, columns = 2, labelWidth = 156, layout = "row", className, ...props }: KeyValueGridProps) {
  return (
    <dl className={cn("grid gap-x-8 gap-y-4", COLUMNS[columns], className)} {...props}>
      {items.map((item, index) => {
        const empty = item.value === undefined || item.value === null || item.value === "";
        return (
          <div key={index} className={cn("min-w-0", layout === "row" ? "flex items-baseline gap-4" : "flex flex-col gap-1", item.full && "col-span-full")}>
            <dt className="shrink-0 text-sm font-medium text-ink-3" style={layout === "row" ? { width: labelWidth } : undefined}>
              {item.label}
            </dt>
            <dd className="min-w-0 break-words text-sm font-semibold text-ink">{empty ? "-" : item.value}</dd>
          </div>
        );
      })}
    </dl>
  );
}
