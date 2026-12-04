import { createContext, forwardRef, useContext, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Slot } from "radix-ui";
import { cva, type VariantProps } from "class-variance-authority";
import { Loader2 } from "lucide-react";
import { cn } from "@/lib/cn";

export const buttonVariants = cva(
  "relative inline-flex shrink-0 select-none items-center justify-center whitespace-nowrap font-semibold " +
    "transition-[background-color,border-color,color,transform,box-shadow] duration-150 ease-out " +
    "active:scale-[0.98] disabled:pointer-events-none disabled:active:scale-100 " +
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
  {
    variants: {
      variant: {
        primary: "bg-primary text-primary-fg hover:bg-primary-hover disabled:bg-disabled disabled:text-ink-3",
        secondary:
          "border border-ink bg-surface text-ink hover:bg-subtle disabled:border-line-strong disabled:text-ink-3",
        outline:
          "border border-line bg-surface text-ink hover:border-line-strong hover:bg-subtle disabled:text-ink-3",
        ghost: "bg-transparent text-ink hover:bg-subtle disabled:text-ink-3",
        danger: "bg-danger text-white hover:bg-danger-hover disabled:bg-disabled disabled:text-ink-3",
        brand: "bg-brand text-white hover:bg-brand-hover disabled:bg-disabled disabled:text-ink-3",
        link: "h-auto! rounded-sm! px-0! text-brand hover:text-brand-hover hover:underline underline-offset-4 disabled:text-ink-3 active:scale-100",
      },
      size: {
        sm: "h-10 gap-2 rounded-[10px] px-4 text-sm [&_svg]:size-4",
        md: "h-12 gap-2 rounded-control px-5 text-sm [&_svg]:size-[18px]",
        lg: "h-14 gap-2.5 rounded-control px-6 text-base [&_svg]:size-5",
      },
      fullWidth: { true: "w-full", false: "" },
    },
    defaultVariants: { variant: "primary", fullWidth: false },
  },
);

export type ButtonSize = "sm" | "md" | "lg";
export type ButtonVariant = NonNullable<VariantProps<typeof buttonVariants>["variant"]>;

/** Overlays set this so buttons placed in their footers get the reference size without a `size` prop. */
export const ButtonSizeContext = createContext<ButtonSize>("lg");

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  /** sm 40 · md 48 · lg 56. Default: `lg` on pages and in drawers, `md` inside Modal / popover footers (via context). */
  size?: ButtonSize;
  fullWidth?: boolean;
  leadingIcon?: ReactNode;
  trailingIcon?: ReactNode;
  /** Shows a spinner, keeps the width and blocks clicks. */
  loading?: boolean;
  /** Render the child element (e.g. a router `<Link>`) with button styling. */
  asChild?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant, size, fullWidth, leadingIcon, trailingIcon, loading = false, asChild = false, disabled, children, type, ...props },
  ref,
) {
  const contextSize = useContext(ButtonSizeContext);
  const classes = cn(buttonVariants({ variant, size: size ?? contextSize, fullWidth }), className);

  if (asChild) {
    return (
      <Slot.Root ref={ref} className={classes} {...props}>
        {children}
      </Slot.Root>
    );
  }

  return (
    <button
      ref={ref}
      type={type ?? "button"}
      className={classes}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      data-loading={loading || undefined}
      {...props}
    >
      {loading ? (
        <span className="absolute inset-0 grid place-items-center">
          <Loader2 className="animate-spin-fast" aria-hidden />
        </span>
      ) : null}
      <span className={cn("contents", loading && "[&>*]:invisible")}>
        {leadingIcon ? <span className="inline-flex shrink-0">{leadingIcon}</span> : null}
        {children ? <span>{children}</span> : null}
        {trailingIcon ? <span className="inline-flex shrink-0">{trailingIcon}</span> : null}
      </span>
    </button>
  );
});
