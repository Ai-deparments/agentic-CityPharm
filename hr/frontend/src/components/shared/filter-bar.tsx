import type { CSSProperties, HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export interface FilterBarProps extends HTMLAttributes<HTMLDivElement> {}

/** Row of filters under a card header: 16 px gaps, wraps on narrow screens. Put `FilterItem`s (or any controls) inside. */
export function FilterBar({ className, ...props }: FilterBarProps) {
  return <div role="search" className={cn("flex flex-wrap items-center gap-4", className)} {...props} />;
}

export interface FilterItemProps extends HTMLAttributes<HTMLDivElement> {
  /** Takes the remaining width (search field, date range). */
  grow?: boolean;
  /** Fixed width in px (selects are ~150–220 in the reference). Ignored with `grow`. */
  width?: number;
  /** Lower bound in px when growing. Default 220. */
  minWidth?: number;
}

export function FilterItem({ grow = false, width, minWidth, className, style, ...props }: FilterItemProps) {
  const sizing: CSSProperties = grow ? { minWidth: minWidth ?? 220 } : { width: width ?? 180, minWidth };
  return <div className={cn("min-w-0", grow ? "flex-1" : "shrink-0 max-sm:w-full!", className)} style={{ ...sizing, ...style }} {...props} />;
}
