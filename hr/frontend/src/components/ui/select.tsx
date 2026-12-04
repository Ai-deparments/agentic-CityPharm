import { forwardRef, type ReactNode } from "react";
import { Select as SelectPrimitive } from "radix-ui";
import { Check, ChevronDown } from "lucide-react";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import { useFieldControl } from "./field";
import { controlShell, type ControlSize } from "./input";

/** Radix forbids "" as an item value; the kit maps it so `{ value: "", label: "All Status" }` just works. */
const EMPTY = "__hr_empty__";
const toRadix = (value: string | undefined, hasEmptyOption = true) => (value === "" && hasEmptyOption ? EMPTY : value);
const fromRadix = (value: string) => (value === EMPTY ? "" : value);

export interface SelectOption<V extends string = string> {
  value: V;
  label: ReactNode;
  /** Plain text used in the trigger when `label` is not a string. */
  textValue?: string;
  disabled?: boolean;
  /** Small gray line under the label inside the list. */
  description?: ReactNode;
  icon?: ReactNode;
}

export interface SelectProps<V extends string = string> {
  options: readonly SelectOption<V>[];
  value?: V;
  defaultValue?: V;
  onValueChange?: (value: V) => void;
  placeholder?: string;
  /** sm 40 · md 52 (default) · lg 56 */
  size?: ControlSize;
  /** outline (default) · filled (gray, no border) · ghost (text + chevron only, e.g. "All Time") */
  variant?: "outline" | "filled" | "ghost";
  invalid?: boolean;
  disabled?: boolean;
  /** Text shown before the value inside the trigger, e.g. "Show" → "Show 8". */
  prefix?: ReactNode;
  leading?: ReactNode;
  id?: string;
  name?: string;
  className?: string;
  contentClassName?: string;
  align?: "start" | "center" | "end";
  side?: "top" | "bottom";
  "aria-label"?: string;
  "aria-describedby"?: string;
  onBlur?: () => void;
}

function SelectInner<V extends string = string>(
  {
    options,
    value,
    defaultValue,
    onValueChange,
    placeholder,
    size = "md",
    variant = "outline",
    invalid: invalidProp,
    disabled = false,
    prefix,
    leading,
    id,
    name,
    className,
    contentClassName,
    align = "start",
    side = "bottom",
    onBlur,
    ...aria
  }: SelectProps<V>,
  ref: React.ForwardedRef<HTMLButtonElement>,
) {
  const compact = size === "sm";
  const field = useFieldControl();
  const invalid = invalidProp ?? Boolean(field.invalid);
  // "" selects the "" option when one exists (filters); otherwise it means "nothing chosen" and shows the placeholder (forms).
  const hasEmptyOption = options.some((option) => option.value === "");
  return (
    <SelectPrimitive.Root
      value={toRadix(value, hasEmptyOption)}
      defaultValue={toRadix(defaultValue, hasEmptyOption)}
      onValueChange={(next) => onValueChange?.(fromRadix(next) as V)}
      disabled={disabled}
      name={name}
    >
      <SelectPrimitive.Trigger
        ref={ref}
        id={id ?? field.id}
        onBlur={onBlur}
        aria-invalid={invalid || undefined}
        aria-describedby={field.describedBy}
        className={cn(
          "group/select cursor-pointer justify-between text-left outline-none data-[placeholder]:text-ink-3",
          variant === "ghost"
            ? "inline-flex h-9 w-auto items-center gap-2 rounded-sm px-2 text-sm font-medium text-ink-2 transition-colors duration-150 hover:bg-subtle hover:text-ink focus-visible:outline-2 focus-visible:outline-brand"
            : cn(
                controlShell({ size, invalid, disabled, variant }),
                "focus-visible:border-focus focus-visible:shadow-focus data-[state=open]:border-focus",
              ),
          className,
        )}
        {...aria}
      >
        <span className="flex min-w-0 items-center gap-2">
          {leading ? <span className="inline-flex shrink-0 text-ink-3 [&_svg]:size-5">{leading}</span> : null}
          {prefix ? <span className="shrink-0">{prefix}</span> : null}
          <span className="truncate">
            <SelectPrimitive.Value placeholder={placeholder ?? t("common.action.select")} />
          </span>
        </span>
        <SelectPrimitive.Icon asChild>
          <ChevronDown
            aria-hidden
            className={cn(
              "shrink-0 text-ink transition-transform duration-200 ease-out group-data-[state=open]/select:rotate-180",
              compact || variant === "ghost" ? "size-4" : "size-5",
              disabled && "text-ink-3",
            )}
          />
        </SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>

      <SelectPrimitive.Portal>
        <SelectPrimitive.Content
          position="popper"
          side={side}
          align={align}
          sideOffset={8}
          collisionPadding={16}
          className={cn(
            "hr-pop z-[70] max-h-[min(var(--radix-select-content-available-height),420px)] min-w-[max(var(--radix-select-trigger-width),200px)] overflow-hidden rounded-card bg-surface shadow-popover outline-none",
            compact && "min-w-[max(var(--radix-select-trigger-width),120px)] rounded-control",
            contentClassName,
          )}
        >
          <SelectPrimitive.Viewport className={cn("flex flex-col gap-1", compact ? "p-1.5" : "p-3")}>
            {options.map((option) => (
              <SelectPrimitive.Item
                key={option.value}
                value={toRadix(option.value) ?? EMPTY}
                disabled={option.disabled}
                textValue={option.textValue ?? (typeof option.label === "string" ? option.label : undefined)}
                className={cn(
                  "relative flex cursor-pointer select-none items-center gap-3 rounded-sm text-sm font-semibold text-ink outline-none",
                  "transition-colors duration-150 data-[highlighted]:bg-subtle data-[state=checked]:bg-subtle data-[disabled]:cursor-not-allowed data-[disabled]:text-ink-3",
                  compact ? "min-h-9 px-3 py-1.5 pr-9" : "min-h-[52px] px-4 py-2.5 pr-12",
                )}
              >
                {option.icon ? <span className="inline-flex shrink-0 text-ink-3 [&_svg]:size-5">{option.icon}</span> : null}
                <span className="flex min-w-0 flex-col">
                  <SelectPrimitive.ItemText>{option.label}</SelectPrimitive.ItemText>
                  {option.description ? <span className="text-xs font-medium text-ink-3">{option.description}</span> : null}
                </span>
                <SelectPrimitive.ItemIndicator className={cn("absolute top-1/2 -translate-y-1/2", compact ? "right-3" : "right-4")}>
                  <Check className={cn("text-brand", compact ? "size-4" : "size-5")} strokeWidth={2.25} aria-hidden />
                </SelectPrimitive.ItemIndicator>
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  );
}

/** Single-value select. Selected option = subtle row + green check; chevron rotates when open. */
export const Select = forwardRef(SelectInner) as <V extends string = string>(
  props: SelectProps<V> & { ref?: React.Ref<HTMLButtonElement> },
) => ReactNode;

/** Convenience: build options from a list of strings. */
export function toOptions<V extends string>(values: readonly V[], allLabel?: string): SelectOption<V | "">[] {
  const mapped: SelectOption<V | "">[] = values.map((value) => ({ value, label: value }));
  return allLabel ? [{ value: "", label: allLabel }, ...mapped] : mapped;
}
