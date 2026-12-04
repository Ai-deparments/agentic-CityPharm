import { forwardRef, type ComponentPropsWithoutRef } from "react";
import { Popover as PopoverPrimitive } from "radix-ui";
import { cn } from "@/lib/cn";

export const Popover = PopoverPrimitive.Root;
export const PopoverTrigger = PopoverPrimitive.Trigger;
export const PopoverAnchor = PopoverPrimitive.Anchor;
export const PopoverClose = PopoverPrimitive.Close;

export interface PopoverContentProps extends ComponentPropsWithoutRef<typeof PopoverPrimitive.Content> {
  /** none · sm 12 · md 16 (default) · lg 24 */
  padding?: "none" | "sm" | "md" | "lg";
}

const PADDING = { none: "", sm: "p-3", md: "p-4", lg: "p-6" } as const;

/** White panel, radius 16, soft diffuse shadow, no backdrop. Fades in with a 6 px shift. */
export const PopoverContent = forwardRef<HTMLDivElement, PopoverContentProps>(function PopoverContent(
  { className, padding = "md", align = "start", sideOffset = 8, collisionPadding = 16, ...props },
  ref,
) {
  return (
    <PopoverPrimitive.Portal>
      <PopoverPrimitive.Content
        ref={ref}
        align={align}
        sideOffset={sideOffset}
        collisionPadding={collisionPadding}
        className={cn("hr-pop z-[70] rounded-card bg-surface text-ink shadow-popover outline-none", PADDING[padding], className)}
        {...props}
      />
    </PopoverPrimitive.Portal>
  );
});
