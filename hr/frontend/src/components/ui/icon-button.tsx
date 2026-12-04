import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cva } from "class-variance-authority";
import { cn } from "@/lib/cn";

const iconButtonVariants = cva(
  "inline-flex shrink-0 items-center justify-center transition-[background-color,color,transform,border-color] duration-150 ease-out " +
    "active:scale-95 disabled:pointer-events-none disabled:opacity-45 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
  {
    variants: {
      size: {
        sm: "size-8 rounded-sm [&_svg]:size-4",
        md: "size-10 rounded-[10px] [&_svg]:size-[18px]",
        lg: "size-12 rounded-control [&_svg]:size-5",
      },
      variant: { solid: "", soft: "", ghost: "", outline: "border border-line bg-surface" },
      tone: { view: "", edit: "", delete: "", neutral: "" },
      round: { true: "rounded-full!", false: "" },
    },
    compoundVariants: [
      { variant: "solid", tone: "view", className: "bg-brand text-white hover:bg-brand-hover" },
      { variant: "solid", tone: "edit", className: "bg-info text-white hover:bg-info-hover" },
      { variant: "solid", tone: "delete", className: "bg-danger text-white hover:bg-danger-hover" },
      { variant: "solid", tone: "neutral", className: "bg-primary text-primary-fg hover:bg-primary-hover" },
      { variant: "soft", tone: "view", className: "bg-brand-soft text-brand hover:bg-brand hover:text-white" },
      { variant: "soft", tone: "edit", className: "bg-info-soft text-info hover:bg-info hover:text-white" },
      { variant: "soft", tone: "delete", className: "bg-danger-soft text-danger hover:bg-danger hover:text-white" },
      { variant: "soft", tone: "neutral", className: "bg-subtle text-ink-2 hover:bg-disabled hover:text-ink" },
      { variant: "ghost", tone: "view", className: "text-brand hover:bg-brand-soft" },
      { variant: "ghost", tone: "edit", className: "text-info hover:bg-info-soft" },
      { variant: "ghost", tone: "delete", className: "text-danger hover:bg-danger-soft" },
      { variant: "ghost", tone: "neutral", className: "text-ink-2 hover:bg-subtle hover:text-ink" },
      { variant: "outline", tone: "view", className: "text-brand hover:border-brand" },
      { variant: "outline", tone: "edit", className: "text-info hover:border-info" },
      { variant: "outline", tone: "delete", className: "text-danger hover:border-danger" },
      { variant: "outline", tone: "neutral", className: "text-ink hover:border-line-strong hover:bg-subtle" },
    ],
    defaultVariants: { size: "sm", variant: "solid", tone: "neutral", round: false },
  },
);

export type IconButtonTone = "view" | "edit" | "delete" | "neutral";
export type IconButtonVariant = "solid" | "soft" | "ghost" | "outline";

export interface IconButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "aria-label"> {
  /** Required: icon-only buttons need an accessible name. */
  "aria-label": string;
  /** view = green, edit = blue, delete = red (reference row actions), neutral = navy / gray. */
  tone?: IconButtonTone;
  /** solid = filled reference square; ghost = icon only (kebab, pencil in card headers). */
  variant?: IconButtonVariant;
  /** sm 32 (table rows) · md 40 · lg 48 */
  size?: "sm" | "md" | "lg";
  round?: boolean;
}

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { className, tone, variant, size, round, type, title, ...props },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type ?? "button"}
      title={title ?? props["aria-label"]}
      className={cn(iconButtonVariants({ tone, variant, size, round }), className)}
      {...props}
    />
  );
});
