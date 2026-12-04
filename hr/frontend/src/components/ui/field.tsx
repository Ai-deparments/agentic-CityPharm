import { cloneElement, createContext, isValidElement, useContext, useId, useMemo, type HTMLAttributes, type LabelHTMLAttributes, type ReactElement, type ReactNode } from "react";
import { CircleAlert } from "lucide-react";
import { cn } from "@/lib/cn";
import { HelpTip } from "@/components/shared/help-tip";

export interface FieldControlState {
  id?: string;
  invalid?: boolean;
  describedBy?: string;
}

const EMPTY_STATE: FieldControlState = {};
const FieldContext = createContext<FieldControlState>(EMPTY_STATE);

/** Kit controls call this to pick up `id`, `invalid` and `aria-describedby` from the nearest `Field` (also through a `Controller`). */
export const useFieldControl = () => useContext(FieldContext);

/** Stops Field state from leaking into nested controls that are not the field itself (e.g. an input inside a popover). */
export function FieldReset({ children }: { children: ReactNode }) {
  return <FieldContext.Provider value={EMPTY_STATE}>{children}</FieldContext.Provider>;
}

export interface LabelProps extends LabelHTMLAttributes<HTMLLabelElement> {
  required?: boolean;
}

export function Label({ className, required, children, ...props }: LabelProps) {
  return (
    <label className={cn("block text-sm font-medium leading-5 text-ink", className)} {...props}>
      {children}
      {required ? (
        <span className="ml-0.5 text-danger" aria-hidden>
          *
        </span>
      ) : null}
    </label>
  );
}

export interface FieldErrorProps extends HTMLAttributes<HTMLParagraphElement> {}

/** Red inline message with the reference circle-alert icon. Renders nothing when empty. */
export function FieldError({ className, children, ...props }: FieldErrorProps) {
  if (!children) return null;
  return (
    <p role="alert" className={cn("flex items-start gap-1.5 text-xs font-medium leading-4 text-danger", className)} {...props}>
      <CircleAlert className="mt-px size-3.5 shrink-0" aria-hidden />
      <span>{children}</span>
    </p>
  );
}

interface ControlLikeProps {
  id?: string;
  "aria-invalid"?: boolean | "true" | "false" | "grammar" | "spelling";
  "aria-describedby"?: string;
}

export interface FieldProps extends Omit<HTMLAttributes<HTMLDivElement>, "children"> {
  label?: ReactNode;
  required?: boolean;
  /** 12 px gray helper under the control (hidden while an error is shown). */
  hint?: ReactNode;
  /** Error text, e.g. `errors.firstName?.message` from react-hook-form. */
  error?: ReactNode;
  /** Explicit id for the control; generated when omitted. */
  htmlFor?: string;
  /** Extra content on the label row, right-aligned (e.g. a link). */
  labelAction?: ReactNode;
  /** A «?» after the label that opens this plain explanation (ux-0412: for words a person may not know). */
  tip?: string;
  /** The control. Kit controls anywhere inside (also inside a `Controller`) pick up `id`, `invalid` and `aria-describedby` automatically. */
  children: ReactNode;
}

/** Label + required asterisk + control + hint / error. Works with `register()` and with `Controller`. */
export function Field({ label, required, hint, error, htmlFor, labelAction, tip, className, children, ...props }: FieldProps) {
  const generatedId = useId();
  const id = htmlFor ?? generatedId;
  const messageId = `${id}-message`;
  const hasError = Boolean(error);
  const describedBy = hasError || hint ? messageId : undefined;

  const state = useMemo<FieldControlState>(() => ({ id, invalid: hasError, describedBy }), [id, hasError, describedBy]);

  // Kit controls read the context; a native element passed directly gets the attributes cloned in.
  let control: ReactNode = children;
  if (isValidElement(children) && typeof children.type === "string") {
    const child = children as ReactElement<ControlLikeProps>;
    control = cloneElement(child, {
      id: child.props.id ?? id,
      "aria-describedby": child.props["aria-describedby"] ?? describedBy,
      "aria-invalid": child.props["aria-invalid"] ?? (hasError || undefined),
    });
  }

  return (
    <div className={cn("flex min-w-0 flex-col gap-2.5", className)} {...props}>
      {label || labelAction ? (
        <div className="flex items-center justify-between gap-3">
          {label ? (
            <span className="flex min-w-0 items-center gap-2">
              <Label htmlFor={id} required={required}>
                {label}
              </Label>
              {tip ? <HelpTip label={typeof label === "string" ? label : tip}>{tip}</HelpTip> : null}
            </span>
          ) : (
            <span />
          )}
          {labelAction}
        </div>
      ) : null}
      <FieldContext.Provider value={state}>{control}</FieldContext.Provider>
      {hasError ? (
        <FieldError id={messageId}>{error}</FieldError>
      ) : hint ? (
        <p id={messageId} className="text-xs font-medium leading-4 text-ink-3">
          {hint}
        </p>
      ) : null}
    </div>
  );
}
