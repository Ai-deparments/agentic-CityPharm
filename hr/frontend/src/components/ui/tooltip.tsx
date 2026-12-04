import type { ReactNode } from "react";
import { Tooltip as TooltipPrimitive } from "radix-ui";
import { cn } from "@/lib/cn";

export interface TooltipProps {
  /** Tooltip text. Falsy = render the child without a tooltip. */
  content: ReactNode;
  /** One focusable element (button, link, icon button). */
  children: ReactNode;
  side?: "top" | "right" | "bottom" | "left";
  align?: "start" | "center" | "end";
  delay?: number;
  className?: string;
}

/** Small navy hint on hover / focus. Self-contained: no provider needed. */
export function Tooltip({ content, children, side = "top", align = "center", delay = 250, className }: TooltipProps) {
  if (!content) return <>{children}</>;
  return (
    <TooltipPrimitive.Provider delayDuration={delay} skipDelayDuration={200}>
      <TooltipPrimitive.Root>
        <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content
            side={side}
            align={align}
            sideOffset={8}
            collisionPadding={12}
            className={cn(
              "hr-pop z-[80] max-w-[260px] rounded-sm bg-navy-900 px-3 py-2 text-xs font-medium leading-[18px] text-white shadow-popover",
              className,
            )}
          >
            {content}
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  );
}
