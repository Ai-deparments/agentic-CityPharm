import { Check } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";

export interface StepperStep {
  label: ReactNode;
}

export interface StepperProps {
  steps: readonly StepperStep[];
  /** Zero-based index of the active step. */
  current: number;
  /** Makes earlier steps clickable. */
  onStepClick?: (index: number) => void;
  /** md = 36 px circles, 18 px labels (drawer header, frame 66) · sm = 28 px circles, 14 px labels */
  size?: "sm" | "md";
  className?: string;
}

/** Numbered circles. Active = pale green circle with green number; done = green with check; upcoming = outlined. */
export function Stepper({ steps, current, onStepClick, size = "md", className }: StepperProps) {
  const t = useT();
  return (
    <ol className={cn("flex flex-wrap items-center", size === "md" ? "gap-x-8 gap-y-3" : "gap-x-6 gap-y-2", className)}>
      {steps.map((step, index) => {
        const state = index < current ? "done" : index === current ? "active" : "upcoming";
        const clickable = Boolean(onStepClick) && index < current;
        const content = (
          <>
            <span
              className={cn(
                "grid shrink-0 place-items-center rounded-full font-semibold transition-colors duration-200 ease-out",
                size === "md" ? "size-9 text-base" : "size-7 text-xs",
                state === "active" && "bg-brand-soft text-brand",
                state === "done" && "bg-brand text-white",
                state === "upcoming" && "border border-line bg-surface text-ink-2",
              )}
            >
              {state === "done" ? <Check className={size === "md" ? "size-4" : "size-3.5"} strokeWidth={2.5} aria-hidden /> : index + 1}
            </span>
            <span className={cn("font-medium text-ink", size === "md" ? "text-lg" : "text-sm", state === "upcoming" && "text-ink")}>
              <span className="sr-only">{t("components.stepper.step", { n: index + 1 })}: </span>
              {step.label}
            </span>
          </>
        );
        return (
          <li key={index} aria-current={state === "active" ? "step" : undefined}>
            {clickable ? (
              <button type="button" onClick={() => onStepClick?.(index)} className="flex items-center gap-3 rounded-sm">
                {content}
              </button>
            ) : (
              <span className="flex items-center gap-3">{content}</span>
            )}
          </li>
        );
      })}
    </ol>
  );
}
