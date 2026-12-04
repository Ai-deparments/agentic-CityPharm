import type { HTMLAttributes, ReactNode } from "react";
import { CircleAlert, CircleCheck, Info, TriangleAlert } from "lucide-react";
import { cn } from "@/lib/cn";

export type AlertTone = "info" | "success" | "warn" | "danger";

export interface AlertProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  tone?: AlertTone;
  /** Optional bold first line. */
  title?: ReactNode;
  /** Right-aligned slot (link, button). */
  action?: ReactNode;
}

const TONE: Record<AlertTone, { box: string; icon: ReactNode }> = {
  info: { box: "bg-info-soft text-info", icon: <Info /> },
  success: { box: "bg-brand-soft text-brand", icon: <CircleCheck /> },
  warn: { box: "bg-warn-soft text-warn", icon: <TriangleAlert /> },
  danger: { box: "bg-danger-soft text-danger", icon: <CircleAlert /> },
};

/** Inline tinted banner, e.g. the blue "You can only update the attendance record within the last 31 days." (frame 45). */
export function Alert({ tone = "info", title, action, className, children, ...props }: AlertProps) {
  return (
    <div role="status" className={cn("flex items-center gap-3 rounded-control px-5 py-3.5 text-sm font-medium", TONE[tone].box, className)} {...props}>
      <span className="inline-flex shrink-0 [&_svg]:size-5" aria-hidden>
        {TONE[tone].icon}
      </span>
      <div className="min-w-0 flex-1">
        {title ? <p className="font-bold">{title}</p> : null}
        {children}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}
