import { forwardRef, useId, type ReactNode } from "react";
import { Checkbox as CheckboxPrimitive } from "radix-ui";
import { Check, Minus } from "lucide-react";
import { cn } from "@/lib/cn";

export interface CheckboxProps {
  checked?: boolean | "indeterminate";
  defaultChecked?: boolean;
  onCheckedChange?: (checked: boolean) => void;
  disabled?: boolean;
  /** sm 16 (table rows) · md 20 (forms) */
  size?: "sm" | "md";
  /** Optional clickable text to the right. */
  label?: ReactNode;
  invalid?: boolean;
  id?: string;
  name?: string;
  value?: string;
  className?: string;
  "aria-label"?: string;
  "aria-describedby"?: string;
  onClick?: (event: React.MouseEvent<HTMLButtonElement>) => void;
}

export const Checkbox = forwardRef<HTMLButtonElement, CheckboxProps>(function Checkbox(
  { size = "md", label, invalid, className, onCheckedChange, id, ...props },
  ref,
) {
  const generatedId = useId();
  const controlId = id ?? generatedId;
  const box = (
    <CheckboxPrimitive.Root
      ref={ref}
      id={controlId}
      onCheckedChange={(state) => onCheckedChange?.(state === true)}
      aria-invalid={invalid || undefined}
      className={cn(
        "grid shrink-0 place-items-center border border-line-strong bg-surface text-white outline-none",
        "transition-[background-color,border-color,box-shadow] duration-150 ease-out hover:border-brand",
        "focus-visible:shadow-focus data-[state=checked]:border-brand data-[state=checked]:bg-brand data-[state=indeterminate]:border-brand data-[state=indeterminate]:bg-brand",
        "disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "size-4 rounded-[5px]" : "size-5 rounded-[6px]",
        invalid && "border-danger",
        !label && className,
      )}
      {...props}
    >
      <CheckboxPrimitive.Indicator className="grid place-items-center">
        {props.checked === "indeterminate" ? (
          <Minus className={size === "sm" ? "size-3" : "size-3.5"} strokeWidth={3} aria-hidden />
        ) : (
          <Check className={size === "sm" ? "size-3" : "size-3.5"} strokeWidth={3} aria-hidden />
        )}
      </CheckboxPrimitive.Indicator>
    </CheckboxPrimitive.Root>
  );

  if (!label) return box;
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      {box}
      <label htmlFor={controlId} className="cursor-pointer select-none text-sm font-medium text-ink-2">
        {label}
      </label>
    </span>
  );
});
