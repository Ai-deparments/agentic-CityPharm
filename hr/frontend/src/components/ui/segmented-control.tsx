import { useId, type ReactNode } from "react";
import { RadioGroup as RadioGroupPrimitive } from "radix-ui";
import { MotionConfig, motion } from "motion/react";
import { cn } from "@/lib/cn";

export interface SegmentedOption<V extends string = string> {
  value: V;
  /** Text for the `text` variant. */
  label?: ReactNode;
  /** Icon for the `icon` variant (optional leading icon in `text`). */
  icon?: ReactNode;
  /** Accessible name; required for icon-only options. */
  ariaLabel?: string;
  disabled?: boolean;
}

export interface SegmentedControlProps<V extends string = string> {
  options: readonly SegmentedOption<V>[];
  value: V;
  onValueChange: (value: V) => void;
  /** text = white raised segment (Light / Dark). icon = green circle behind the active icon (list / grid switch). */
  variant?: "text" | "icon";
  size?: "sm" | "md";
  fullWidth?: boolean;
  className?: string;
  "aria-label"?: string;
}

export function SegmentedControl<V extends string = string>({
  options,
  value,
  onValueChange,
  variant = "text",
  size = "md",
  fullWidth = false,
  className,
  ...aria
}: SegmentedControlProps<V>) {
  const layoutId = useId();
  const iconOnly = variant === "icon";
  return (
    <MotionConfig reducedMotion="user">
      <RadioGroupPrimitive.Root
        value={value}
        onValueChange={(next) => onValueChange(next as V)}
        orientation="horizontal"
        className={cn("inline-flex items-center rounded-full bg-subtle p-1", fullWidth && "flex w-full", iconOnly ? "gap-0.5" : "gap-1", className)}
        {...aria}
      >
        {options.map((option) => {
          const active = option.value === value;
          return (
            <RadioGroupPrimitive.Item
              key={option.value}
              value={option.value}
              disabled={option.disabled}
              aria-label={option.ariaLabel}
              title={option.ariaLabel}
              className={cn(
                "relative inline-flex items-center justify-center gap-2 rounded-full font-semibold outline-none transition-colors duration-150 ease-out focus-visible:shadow-focus disabled:opacity-45",
                fullWidth && "flex-1",
                iconOnly ? (size === "sm" ? "size-8" : "size-9") : size === "sm" ? "h-8 px-4 text-xs" : "h-10 px-5 text-sm",
                iconOnly ? (active ? "text-white" : "text-ink-3 hover:text-ink-2") : active ? "text-ink" : "text-ink-3 hover:text-ink-2",
              )}
            >
              {active ? (
                <motion.span
                  layoutId={`${layoutId}-pill`}
                  className={cn("absolute inset-0 rounded-full", iconOnly ? "bg-brand" : "bg-surface shadow-raised")}
                  transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
                />
              ) : null}
              {option.icon ? <span className={cn("relative inline-flex", iconOnly ? "[&_svg]:size-4" : "[&_svg]:size-4")}>{option.icon}</span> : null}
              {!iconOnly && option.label ? <span className="relative">{option.label}</span> : null}
            </RadioGroupPrimitive.Item>
          );
        })}
      </RadioGroupPrimitive.Root>
    </MotionConfig>
  );
}
