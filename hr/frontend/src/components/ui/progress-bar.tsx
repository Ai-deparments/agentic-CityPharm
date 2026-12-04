import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export type ProgressTone = "auto" | "danger" | "warn" | "success" | "info";

export interface ProgressBarProps extends Omit<HTMLAttributes<HTMLDivElement>, "children"> {
  /** 0–`max`. */
  value: number;
  max?: number;
  /** auto (default): red below 34 %, yellow below 67 %, green otherwise. */
  tone?: ProgressTone;
  /** sm 4 px (reference list rows) · md 8 px */
  size?: "sm" | "md";
  /** Appends the bold percentage, as in "▬ 50%". */
  showValue?: boolean;
}

const FILL: Record<Exclude<ProgressTone, "auto">, string> = {
  danger: "bg-danger",
  warn: "bg-yellow",
  success: "bg-brand",
  info: "bg-info",
};

export const progressTone = (percent: number): Exclude<ProgressTone, "auto"> => (percent < 34 ? "danger" : percent < 67 ? "warn" : "success");

export function ProgressBar({ value, max = 100, tone = "auto", size = "sm", showValue = false, className, ...props }: ProgressBarProps) {
  const percent = max <= 0 ? 0 : Math.min(100, Math.max(0, (value / max) * 100));
  const resolved = tone === "auto" ? progressTone(percent) : tone;
  return (
    <div className={cn("flex items-center gap-2.5", className)} {...props}>
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(percent)}
        className={cn("min-w-10 flex-1 overflow-hidden rounded-full bg-disabled", size === "sm" ? "h-1" : "h-2")}
      >
        <div
          className={cn("h-full origin-left rounded-full transition-transform duration-500 ease-out", FILL[resolved])}
          style={{ transform: `scaleX(${percent / 100})` }}
        />
      </div>
      {showValue ? <span className="text-xs font-bold tabular-nums text-ink">{Math.round(percent)}%</span> : null}
    </div>
  );
}
