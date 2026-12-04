// «?» next to a word a person may not know (ux-0412): a small round button that opens one or two plain sentences.
// A click (or a tap on a phone, where there is no hover) opens it; Esc or a click elsewhere closes it. The visible circle
// is 24 px, the place to hit is 44 px.
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

export interface HelpTipProps {
  /** What the «?» explains, for screen readers: «KPI nima?». */
  label: string;
  children: ReactNode;
  className?: string;
}

export function HelpTip({ label, children, className }: HelpTipProps) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={t("components.helpTip.open", { what: label })}
          className={cn(
            "relative inline-grid size-6 shrink-0 place-items-center rounded-full border border-line-strong bg-surface align-middle text-[13px] font-bold leading-none text-ink-2",
            "transition-colors duration-150 hover:border-ink-3 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
            "after:absolute after:-inset-2.5 after:content-['']",
            className,
          )}
        >
          ?
        </button>
      </PopoverTrigger>
      <PopoverContent padding="md" side="top" className="max-w-[min(20rem,calc(100vw-32px))] text-base leading-snug text-ink">
        <p className="mb-1 text-sm font-bold text-ink-2">{label}</p>
        {children}
      </PopoverContent>
    </Popover>
  );
}
