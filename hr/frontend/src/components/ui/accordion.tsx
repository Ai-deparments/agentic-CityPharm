import { forwardRef, type ComponentPropsWithoutRef, type ReactNode } from "react";
import { Accordion as AccordionPrimitive } from "radix-ui";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/cn";

/** `type="single" collapsible` or `type="multiple"`. Items stack with a 16 px gap. */
export const Accordion = forwardRef<HTMLDivElement, ComponentPropsWithoutRef<typeof AccordionPrimitive.Root>>(function Accordion(
  { className, ...props },
  ref,
) {
  return <AccordionPrimitive.Root ref={ref} className={cn("flex flex-col gap-4", className)} {...props} />;
});

export interface AccordionItemProps extends ComponentPropsWithoutRef<typeof AccordionPrimitive.Item> {
  /** card = bordered rounded row (reference frames 84, 112) · plain = divider only (FAQ lists) */
  variant?: "card" | "plain";
}

export const AccordionItem = forwardRef<HTMLDivElement, AccordionItemProps>(function AccordionItem({ className, variant = "card", ...props }, ref) {
  return (
    <AccordionPrimitive.Item
      ref={ref}
      className={cn(variant === "card" ? "rounded-card border border-line bg-surface" : "border-b border-line", className)}
      {...props}
    />
  );
});

export interface AccordionTriggerProps extends Omit<ComponentPropsWithoutRef<typeof AccordionPrimitive.Trigger>, "children"> {
  children: ReactNode;
  /** left = chevron before the content (onboarding rows, frame 84) · right = chevron at the end (default) */
  chevron?: "left" | "right";
  /** Rendered at the far right, outside the toggle button (badges, icon buttons, progress). */
  actions?: ReactNode;
}

export const AccordionTrigger = forwardRef<HTMLButtonElement, AccordionTriggerProps>(function AccordionTrigger(
  { className, children, chevron = "right", actions, ...props },
  ref,
) {
  const icon = (
    <ChevronDown
      aria-hidden
      className="size-5 shrink-0 text-ink-2 transition-transform duration-200 ease-out group-data-[state=open]/trigger:rotate-180"
      strokeWidth={1.75}
    />
  );
  return (
    <AccordionPrimitive.Header className="flex items-center gap-4 px-6">
      <AccordionPrimitive.Trigger
        ref={ref}
        className={cn(
          "group/trigger flex min-h-[72px] min-w-0 flex-1 items-center gap-4 rounded-sm py-4 text-left text-base font-semibold text-ink outline-none focus-visible:text-brand",
          className,
        )}
        {...props}
      >
        {chevron === "left" ? icon : null}
        <span className="min-w-0 flex-1">{children}</span>
        {chevron === "right" ? icon : null}
      </AccordionPrimitive.Trigger>
      {actions ? <div className="flex shrink-0 items-center gap-3">{actions}</div> : null}
    </AccordionPrimitive.Header>
  );
});

export const AccordionContent = forwardRef<HTMLDivElement, ComponentPropsWithoutRef<typeof AccordionPrimitive.Content>>(function AccordionContent(
  { className, children, ...props },
  ref,
) {
  return (
    <AccordionPrimitive.Content
      ref={ref}
      className="overflow-hidden data-[state=closed]:animate-collapse-up data-[state=open]:animate-collapse-down"
      {...props}
    >
      <div className={cn("px-6 pb-6 text-sm font-medium leading-6 text-ink-2", className)}>{children}</div>
    </AccordionPrimitive.Content>
  );
});
