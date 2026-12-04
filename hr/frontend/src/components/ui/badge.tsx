import { forwardRef, type HTMLAttributes, type ReactNode } from "react";
import { cva } from "class-variance-authority";
import { cn } from "@/lib/cn";

const badgeVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-1 whitespace-nowrap rounded-[6px] font-bold leading-none",
  {
    variants: {
      variant: { tinted: "", solid: "" },
      tone: { success: "", warn: "", danger: "", violet: "", info: "", neutral: "", orange: "", teal: "", dark: "" },
      size: {
        sm: "h-5 px-2 text-[10px]",
        md: "h-[22px] px-2.5 text-[10px]",
        lg: "h-7 px-3 text-xs",
      },
      caps: { true: "uppercase tracking-[0.04em]", false: "tracking-normal" },
      fixed: { true: "w-24 px-1", false: "" },
    },
    compoundVariants: [
      { variant: "tinted", tone: "success", className: "bg-brand-soft text-brand" },
      { variant: "tinted", tone: "warn", className: "bg-warn-soft text-warn" },
      { variant: "tinted", tone: "danger", className: "bg-danger-soft text-danger" },
      { variant: "tinted", tone: "violet", className: "bg-violet-soft text-violet" },
      { variant: "tinted", tone: "info", className: "bg-info-soft text-info" },
      { variant: "tinted", tone: "neutral", className: "bg-subtle text-ink-3" },
      { variant: "tinted", tone: "orange", className: "bg-orange-soft text-orange" },
      { variant: "tinted", tone: "teal", className: "bg-teal-soft text-[#12a594]" },
      { variant: "tinted", tone: "dark", className: "bg-disabled text-ink-2" },
      { variant: "solid", tone: "success", className: "bg-brand text-white" },
      { variant: "solid", tone: "warn", className: "bg-yellow text-navy-900" },
      { variant: "solid", tone: "danger", className: "bg-danger text-white" },
      { variant: "solid", tone: "violet", className: "bg-violet text-white" },
      { variant: "solid", tone: "info", className: "bg-info text-white" },
      { variant: "solid", tone: "neutral", className: "bg-disabled text-ink-2" },
      { variant: "solid", tone: "orange", className: "bg-orange text-white" },
      { variant: "solid", tone: "teal", className: "bg-teal text-navy-900" },
      { variant: "solid", tone: "dark", className: "bg-navy-900 text-white" },
    ],
    defaultVariants: { variant: "tinted", tone: "neutral", size: "md", caps: true, fixed: false },
  },
);

export type BadgeTone = "success" | "warn" | "danger" | "violet" | "info" | "neutral" | "orange" | "teal" | "dark";

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
  /** tinted = status pill (ACTIVE, PENDING…); solid = type badge (CHECKLIST, UPLOAD, HQ…). */
  variant?: "tinted" | "solid";
  size?: "sm" | "md" | "lg";
  /** Uppercase + letter-spacing (default). Set false for values such as "+25,5%". */
  caps?: boolean;
  /** Fixed 96 px width so a status column lines up, as in the reference tables. */
  fixed?: boolean;
  icon?: ReactNode;
}

export const Badge = forwardRef<HTMLSpanElement, BadgeProps>(function Badge(
  { className, tone, variant, size, caps, fixed, icon, children, ...props },
  ref,
) {
  return (
    <span ref={ref} className={cn(badgeVariants({ tone, variant, size, caps, fixed }), className)} {...props}>
      {icon ? <span className="inline-flex [&_svg]:size-3">{icon}</span> : null}
      {children}
    </span>
  );
});

/** Red count bubble (sidebar "8", unread counters). */
export function CountBadge({ count, max = 99, className }: { count: number; max?: number; className?: string }) {
  if (count <= 0) return null;
  return (
    <span className={cn("inline-grid h-6 min-w-6 place-items-center rounded-full bg-danger px-1.5 text-[11px] font-bold leading-none text-white", className)}>
      {count > max ? `${max}+` : count}
    </span>
  );
}
