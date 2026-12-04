import { ChevronLeft, ChevronRight } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";

export interface PaginationProps {
  /** 1-based current page. */
  page: number;
  pageCount: number;
  onPageChange: (page: number) => void;
  /** Pages shown on each side of the current one. Default 1. */
  siblings?: number;
  /** Hide the numbers and keep only the arrows (reference frame 75). */
  arrowsOnly?: boolean;
  className?: string;
}

type Slot = number | "gap-left" | "gap-right";

export function paginationRange(page: number, pageCount: number, siblings = 1): Slot[] {
  const total = Math.max(1, pageCount);
  const visible = siblings * 2 + 5;
  if (total <= visible) return Array.from({ length: total }, (_, i) => i + 1);
  const left = Math.max(page - siblings, 1);
  const right = Math.min(page + siblings, total);
  const showLeftGap = left > 2;
  const showRightGap = right < total - 1;
  if (!showLeftGap && showRightGap) {
    const count = siblings * 2 + 3;
    return [...Array.from({ length: count }, (_, i) => i + 1), "gap-right", total];
  }
  if (showLeftGap && !showRightGap) {
    const count = siblings * 2 + 3;
    return [1, "gap-left", ...Array.from({ length: count }, (_, i) => total - count + 1 + i)];
  }
  return [1, "gap-left", ...Array.from({ length: right - left + 1 }, (_, i) => left + i), "gap-right", total];
}

const square = "grid size-8 place-items-center rounded-sm text-xs font-semibold tabular-nums transition-colors duration-150 ease-out";

export function Pagination({ page, pageCount, onPageChange, siblings = 1, arrowsOnly = false, className }: PaginationProps) {
  const t = useT();
  const total = Math.max(1, pageCount);
  const current = Math.min(Math.max(1, page), total);
  const go = (next: number) => {
    const clamped = Math.min(Math.max(1, next), total);
    if (clamped !== current) onPageChange(clamped);
  };
  return (
    <nav aria-label={t("components.pagination.label")} className={cn("flex min-w-0 max-w-full flex-wrap items-center gap-1", className)}>
      <button
        type="button"
        aria-label={t("common.pagination.previous")}
        disabled={current <= 1}
        onClick={() => go(current - 1)}
        className={cn(square, "mr-3 border border-line text-ink hover:bg-subtle disabled:pointer-events-none disabled:text-ink-3/60")}
      >
        <ChevronLeft className="size-4" strokeWidth={2} />
      </button>
      {arrowsOnly
        ? null
        : paginationRange(current, total, siblings).map((slot) =>
            typeof slot === "number" ? (
              <button
                key={slot}
                type="button"
                aria-label={t("common.pagination.page", { page: slot })}
                aria-current={slot === current ? "page" : undefined}
                onClick={() => go(slot)}
                className={cn(square, slot === current ? "bg-subtle text-ink" : "text-ink hover:bg-subtle")}
              >
                {slot}
              </button>
            ) : (
              <span key={slot} aria-hidden className={cn(square, "text-ink-2")}>
                …
              </span>
            ),
          )}
      <button
        type="button"
        aria-label={t("common.pagination.next")}
        disabled={current >= total}
        onClick={() => go(current + 1)}
        className={cn(square, "ml-3 border border-line text-ink hover:bg-subtle disabled:pointer-events-none disabled:text-ink-3/60")}
      >
        <ChevronRight className="size-4" strokeWidth={2} />
      </button>
    </nav>
  );
}
