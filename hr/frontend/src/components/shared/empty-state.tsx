import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/cn";
import { EmptyIllustration } from "./illustrations";

export interface EmptyStateProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  title: ReactNode;
  description?: ReactNode;
  /** Usually a primary `<Button leadingIcon={<Plus />}>Add New</Button>`. */
  action?: ReactNode;
  /** Custom illustration node; `false` hides it. Default: laptop with magnifier. */
  illustration?: ReactNode | false;
  /** lg = full-page block (frame 96: 32 px title) · md = inside a card · sm = inside a table / popover */
  size?: "sm" | "md" | "lg";
  /** Draws the thin rounded frame the reference puts around a full-page empty area. */
  framed?: boolean;
}

/** Centred illustration + bold heading + gray helper line + action. */
export function EmptyState({ title, description, action, illustration, size = "md", framed = false, className, ...props }: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center text-center",
        size === "lg" && "min-h-[560px] px-6 py-16",
        size === "md" && "px-6 py-12",
        size === "sm" && "px-4 py-4",
        framed && "rounded-card border border-line",
        className,
      )}
      {...props}
    >
      {illustration === false
        ? null
        : (illustration ?? <EmptyIllustration className={cn(size === "lg" && "w-[190px]", size === "md" && "w-[150px]", size === "sm" && "w-[104px]")} />)}
      <h3
        className={cn(
          "font-bold text-ink",
          size === "lg" && "mt-6 text-[32px] leading-10",
          size === "md" && "mt-5 text-xl",
          size === "sm" && "mt-3 text-base",
        )}
      >
        {title}
      </h3>
      {description ? (
        <p
          className={cn(
            "max-w-[520px] font-medium text-ink-2",
            size === "lg" && "mt-4 text-lg",
            size === "md" && "mt-2 text-sm",
            size === "sm" && "mt-1 text-xs",
          )}
        >
          {description}
        </p>
      ) : null}
      {action ? <div className={cn(size === "lg" ? "mt-8" : size === "md" ? "mt-6" : "mt-4")}>{action}</div> : null}
    </div>
  );
}
