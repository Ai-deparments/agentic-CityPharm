import { forwardRef, type HTMLAttributes } from "react";
import { Separator as SeparatorPrimitive } from "radix-ui";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";

export interface SeparatorProps extends HTMLAttributes<HTMLDivElement> {
  orientation?: "horizontal" | "vertical";
  /** Centered caption inside a horizontal rule, e.g. "Or login with". */
  label?: string;
}

export function Separator({ orientation = "horizontal", label, className, ...props }: SeparatorProps) {
  if (label && orientation === "horizontal") {
    return (
      <div role="separator" className={cn("flex items-center gap-4 text-sm font-medium text-ink-2", className)} {...props}>
        <span className="h-px flex-1 bg-line" />
        <span>{label}</span>
        <span className="h-px flex-1 bg-line" />
      </div>
    );
  }
  return (
    <SeparatorPrimitive.Root
      decorative
      orientation={orientation}
      className={cn("shrink-0 bg-line", orientation === "horizontal" ? "h-px w-full" : "h-full w-px self-stretch", className)}
      {...props}
    />
  );
}

export interface SkeletonProps extends HTMLAttributes<HTMLDivElement> {
  /** pill = text line (default) · circle = avatar / icon · block = card / chart area */
  shape?: "pill" | "circle" | "block";
}

/** Flat light-gray placeholder with a soft pulse (reference frames 14, 16). Size it with `className` (h-*, w-*). */
export function Skeleton({ shape = "pill", className, ...props }: SkeletonProps) {
  return (
    <div
      aria-hidden
      className={cn(
        "animate-skeleton bg-skeleton",
        shape === "pill" && "h-3 rounded-full",
        shape === "circle" && "size-10 rounded-full",
        shape === "block" && "rounded-control",
        className,
      )}
      {...props}
    />
  );
}

export interface KbdProps extends HTMLAttributes<HTMLElement> {}

/** Keycap, e.g. `<Kbd>⌘ F</Kbd>`. White on the gray search field in the reference. */
export const Kbd = forwardRef<HTMLElement, KbdProps>(function Kbd({ className, ...props }, ref) {
  return (
    <kbd
      ref={ref}
      className={cn(
        "inline-flex h-7 min-w-7 items-center justify-center gap-1 rounded-[6px] bg-surface px-2 font-sans text-xs font-semibold text-ink shadow-[0_1px_2px_rgb(18_24_40/0.06)]",
        className,
      )}
      {...props}
    />
  );
});

export interface SpinnerProps extends HTMLAttributes<HTMLSpanElement> {
  size?: number;
}

export function Spinner({ size = 20, className, ...props }: SpinnerProps) {
  const t = useT();
  return (
    <span
      role="status"
      aria-label={t("common.state.loading")}
      className={cn("inline-block animate-spin-fast rounded-full border-2 border-line border-t-brand", className)}
      style={{ width: size, height: size }}
      {...props}
    />
  );
}
