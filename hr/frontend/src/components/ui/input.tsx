import { forwardRef, useState, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from "react";
import { Eye, EyeOff, Search } from "lucide-react";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import { useFieldControl } from "./field";

export type ControlSize = "sm" | "md" | "lg";

/** Shared look of every text-like control (input, select trigger, date field). */
export function controlShell({
  size = "md",
  invalid = false,
  readOnly = false,
  disabled = false,
  variant = "outline",
}: {
  size?: ControlSize;
  invalid?: boolean;
  readOnly?: boolean;
  disabled?: boolean;
  variant?: "outline" | "filled";
}) {
  return cn(
    "flex w-full items-center gap-3 rounded-control border text-sm font-medium text-ink",
    "transition-[border-color,box-shadow,background-color] duration-150 ease-out",
    size === "sm" && "h-10 px-3.5",
    size === "md" && "h-[52px] px-[18px]",
    size === "lg" && "h-14 px-5",
    variant === "outline" ? "border-line bg-surface" : "border-transparent bg-subtle",
    !invalid && !readOnly && !disabled && "hover:border-line-strong focus-within:border-focus focus-within:shadow-focus",
    invalid && "border-danger focus-within:shadow-focus-danger",
    readOnly && "border-transparent bg-subtle text-ink-2",
    disabled && "cursor-not-allowed border-transparent bg-disabled text-ink-3",
  );
}

export interface InputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "size"> {
  /** sm 40 · md 52 (reference default) · lg 56 */
  size?: ControlSize;
  /** Red border. `Field` sets this automatically when it has an `error`. */
  invalid?: boolean;
  /** outline (default) or gray filled without border (reference frames 50, 56). */
  variant?: "outline" | "filled";
  leading?: ReactNode;
  trailing?: ReactNode;
  /** Class for the outer wrapper (width, margin). `className` goes to the `<input>` itself. */
  wrapperClassName?: string;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { className, wrapperClassName, size = "md", invalid, variant, leading, trailing, readOnly, disabled, type = "text", id, ...props },
  ref,
) {
  const field = useFieldControl();
  const isInvalid = invalid ?? (props["aria-invalid"] === true || props["aria-invalid"] === "true" || Boolean(field.invalid));
  return (
    <div className={cn(controlShell({ size, invalid: isInvalid, readOnly, disabled, variant }), wrapperClassName)}>
      {leading ? <span className="inline-flex shrink-0 text-ink-3 [&_svg]:size-5">{leading}</span> : null}
      <input
        ref={ref}
        id={id ?? field.id}
        type={type}
        readOnly={readOnly}
        disabled={disabled}
        aria-invalid={isInvalid || undefined}
        aria-describedby={field.describedBy}
        className={cn(
          "h-full min-w-0 flex-1 bg-transparent font-medium text-inherit outline-none placeholder:font-medium placeholder:text-ink-3 disabled:cursor-not-allowed",
          className,
        )}
        {...props}
      />
      {trailing ? <span className="inline-flex shrink-0 items-center text-ink [&_svg]:size-5">{trailing}</span> : null}
    </div>
  );
});

export interface PasswordInputProps extends Omit<InputProps, "type" | "trailing"> {}

export const PasswordInput = forwardRef<HTMLInputElement, PasswordInputProps>(function PasswordInput(props, ref) {
  const [visible, setVisible] = useState(false);
  return (
    <Input
      ref={ref}
      type={visible ? "text" : "password"}
      autoComplete="current-password"
      trailing={
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-label={visible ? t("components.input.hidePassword") : t("components.input.showPassword")}
          aria-pressed={visible}
          className="-mr-1 grid size-8 place-items-center rounded-sm text-ink transition-colors duration-150 hover:bg-subtle"
        >
          {visible ? <Eye /> : <EyeOff />}
        </button>
      }
      {...props}
    />
  );
});

export interface SearchInputProps extends Omit<InputProps, "type" | "trailing" | "onChange" | "value"> {
  value?: string;
  /** Receives the string, not the event. */
  onValueChange?: (value: string) => void;
  onChange?: InputProps["onChange"];
}

/** Search field with the reference trailing magnifier. */
export const SearchInput = forwardRef<HTMLInputElement, SearchInputProps>(function SearchInput(
  { onValueChange, onChange, placeholder, ...props },
  ref,
) {
  return (
    <Input
      ref={ref}
      type="search"
      role="searchbox"
      placeholder={placeholder ?? t("components.input.search")}
      trailing={<Search aria-hidden />}
      onChange={(event) => {
        onChange?.(event);
        onValueChange?.(event.target.value);
      }}
      {...props}
    />
  );
});

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  invalid?: boolean;
}

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(function Textarea(
  { className, invalid, readOnly, disabled, rows = 4, id, ...props },
  ref,
) {
  const field = useFieldControl();
  const isInvalid = invalid ?? (props["aria-invalid"] === true || props["aria-invalid"] === "true" || Boolean(field.invalid));
  return (
    <textarea
      ref={ref}
      id={id ?? field.id}
      rows={rows}
      readOnly={readOnly}
      disabled={disabled}
      aria-invalid={isInvalid || undefined}
      aria-describedby={field.describedBy}
      className={cn(
        "block w-full resize-y rounded-control border border-line bg-surface px-[18px] py-3.5 text-sm font-medium text-ink outline-none",
        "transition-[border-color,box-shadow] duration-150 ease-out placeholder:text-ink-3",
        !isInvalid && !readOnly && !disabled && "hover:border-line-strong focus:border-focus focus:shadow-focus",
        isInvalid && "border-danger focus:shadow-focus-danger",
        readOnly && "border-transparent bg-subtle text-ink-2",
        disabled && "cursor-not-allowed border-transparent bg-disabled text-ink-3",
        className,
      )}
      {...props}
    />
  );
});
