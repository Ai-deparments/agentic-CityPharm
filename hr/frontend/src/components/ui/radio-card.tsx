import { forwardRef, type ReactNode } from "react";
import { RadioGroup as RadioGroupPrimitive } from "radix-ui";
import { cn } from "@/lib/cn";
import { useFieldControl } from "./field";

export interface RadioCardGroupProps<V extends string = string> {
  value?: V;
  defaultValue?: V;
  onValueChange?: (value: V) => void;
  /** Stack direction. `columns` switches to a grid. */
  orientation?: "vertical" | "horizontal";
  columns?: 1 | 2 | 3 | 4;
  disabled?: boolean;
  invalid?: boolean;
  name?: string;
  id?: string;
  className?: string;
  children: ReactNode;
  "aria-label"?: string;
  "aria-describedby"?: string;
}

const COLUMNS = { 1: "grid-cols-1", 2: "grid-cols-2", 3: "grid-cols-3", 4: "grid-cols-4" } as const;

export function RadioCardGroup<V extends string = string>({
  onValueChange,
  orientation = "vertical",
  columns,
  invalid,
  className,
  children,
  id,
  ...props
}: RadioCardGroupProps<V>) {
  const field = useFieldControl();
  return (
    <RadioGroupPrimitive.Root
      id={id ?? field.id}
      orientation={orientation}
      onValueChange={(next) => onValueChange?.(next as V)}
      aria-invalid={(invalid ?? field.invalid) || undefined}
      aria-describedby={field.describedBy}
      className={cn(
        columns ? cn("grid gap-3", COLUMNS[columns]) : orientation === "horizontal" ? "flex flex-wrap gap-3 [&>*]:flex-1" : "flex flex-col gap-3",
        className,
      )}
      {...props}
    >
      {children}
    </RadioGroupPrimitive.Root>
  );
}

export interface RadioCardProps {
  value: string;
  /** Label on the left. */
  label: ReactNode;
  description?: ReactNode;
  /** Leading visual (icon, logo) before the label. */
  icon?: ReactNode;
  disabled?: boolean;
  className?: string;
}

/** Bordered card: label left, ring right; selected = green border + green ring. */
export const RadioCard = forwardRef<HTMLButtonElement, RadioCardProps>(function RadioCard(
  { value, label, description, icon, disabled, className },
  ref,
) {
  return (
    <RadioGroupPrimitive.Item
      ref={ref}
      value={value}
      disabled={disabled}
      className={cn(
        "group/radio flex min-h-[52px] w-full items-center gap-3 rounded-control border border-line bg-surface px-[18px] py-3 text-left outline-none",
        "transition-[border-color,box-shadow,background-color] duration-150 ease-out hover:border-line-strong",
        "focus-visible:shadow-focus data-[state=checked]:border-brand disabled:cursor-not-allowed disabled:opacity-55",
        className,
      )}
    >
      {icon ? <span className="inline-flex shrink-0 text-ink-2 group-data-[state=checked]/radio:text-brand [&_svg]:size-5">{icon}</span> : null}
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="text-sm font-semibold text-ink">{label}</span>
        {description ? <span className="text-xs font-medium leading-[18px] text-ink-2">{description}</span> : null}
      </span>
      <span
        aria-hidden
        className="grid size-5 shrink-0 place-items-center rounded-full border-[1.5px] border-line-strong transition-colors duration-150 group-data-[state=checked]/radio:border-brand"
      >
        <span className="size-2.5 scale-0 rounded-full bg-brand transition-transform duration-150 ease-out group-data-[state=checked]/radio:scale-100" />
      </span>
    </RadioGroupPrimitive.Item>
  );
});
