import { forwardRef, type HTMLAttributes, type ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  /** plain = white, radius 16, very soft shadow (page-level card). bordered = 1 px line, no shadow (card inside a card, list row). */
  variant?: "plain" | "bordered";
  /** none 0 · sm 16 · md 24 (default) · lg 32 */
  padding?: "none" | "sm" | "md" | "lg";
  /** Adds hover feedback for clickable cards. */
  interactive?: boolean;
}

const PADDING = { none: "", sm: "p-4", md: "p-6", lg: "p-8" } as const;

export const Card = forwardRef<HTMLDivElement, CardProps>(function Card(
  { className, variant = "plain", padding = "md", interactive = false, ...props },
  ref,
) {
  return (
    <div
      ref={ref}
      className={cn(
        "min-w-0 rounded-card bg-surface",
        variant === "plain" ? "shadow-card" : "border border-line",
        PADDING[padding],
        interactive && "cursor-pointer transition-[border-color,box-shadow,transform] duration-150 ease-out hover:border-line-strong hover:shadow-raised",
        className,
      )}
      {...props}
    />
  );
});

export interface CardHeaderProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  title: ReactNode;
  description?: ReactNode;
  /** Right-aligned slot: buttons, selects, search. */
  actions?: ReactNode;
  /** lg = 24 px bold (title of a card page, pattern A) · md = 20 px semibold (default) · sm = 16 px */
  size?: "sm" | "md" | "lg";
  /** Thin divider under the header. */
  divider?: boolean;
}

export function CardHeader({ title, description, actions, size = "md", divider = false, className, ...props }: CardHeaderProps) {
  return (
    <div
      className={cn("flex flex-wrap items-center justify-between gap-x-6 gap-y-4", divider && "border-b border-line pb-5", className)}
      {...props}
    >
      <div className="min-w-0">
        <h2
          className={cn(
            "text-ink",
            size === "lg" && "text-2xl font-bold",
            size === "md" && "text-xl font-semibold",
            size === "sm" && "text-base font-semibold",
          )}
        >
          {title}
        </h2>
        {description ? <p className={cn("text-sm font-medium text-ink-2", size === "lg" ? "mt-2" : "mt-1")}>{description}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-3">{actions}</div> : null}
    </div>
  );
}
