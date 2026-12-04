import { forwardRef, useId, type ReactNode } from "react";
import { Switch as SwitchPrimitive } from "radix-ui";
import { Check, Minus } from "lucide-react";
import { cn } from "@/lib/cn";

export interface SwitchProps {
  checked?: boolean;
  defaultChecked?: boolean;
  onCheckedChange?: (checked: boolean) => void;
  disabled?: boolean;
  /** Optional text; `labelSide` places it left (default) or right of the switch. */
  label?: ReactNode;
  labelSide?: "left" | "right";
  id?: string;
  name?: string;
  className?: string;
  "aria-label"?: string;
  "aria-describedby"?: string;
}

/** ON = green track, knob with check. OFF = gray-blue track, knob with dash. */
export const Switch = forwardRef<HTMLButtonElement, SwitchProps>(function Switch(
  { label, labelSide = "left", className, id, ...props },
  ref,
) {
  const generatedId = useId();
  const controlId = id ?? generatedId;
  const control = (
    <SwitchPrimitive.Root
      ref={ref}
      id={controlId}
      className={cn(
        "group/switch relative inline-flex h-6 w-11 shrink-0 items-center rounded-full bg-track outline-none",
        "transition-colors duration-150 ease-out focus-visible:shadow-focus data-[state=checked]:bg-brand",
        "disabled:cursor-not-allowed disabled:opacity-50",
        !label && className,
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb className="pointer-events-none grid size-5 translate-x-0.5 place-items-center rounded-full bg-white shadow-[0_1px_2px_rgb(18_24_40/0.2)] transition-transform duration-150 ease-out data-[state=checked]:translate-x-[22px]">
        <Check className="col-start-1 row-start-1 size-3 text-brand opacity-0 transition-opacity duration-150 group-data-[state=checked]/switch:opacity-100" strokeWidth={3} aria-hidden />
        <Minus className="col-start-1 row-start-1 size-3 text-[#9aa5b4] opacity-100 transition-opacity duration-150 group-data-[state=checked]/switch:opacity-0" strokeWidth={3} aria-hidden />
      </SwitchPrimitive.Thumb>
    </SwitchPrimitive.Root>
  );

  if (!label) return control;
  return (
    <span className={cn("inline-flex items-center gap-3", labelSide === "left" && "flex-row-reverse justify-end", className)}>
      {control}
      <label htmlFor={controlId} className="cursor-pointer select-none text-sm font-medium text-ink">
        {label}
      </label>
    </span>
  );
});
