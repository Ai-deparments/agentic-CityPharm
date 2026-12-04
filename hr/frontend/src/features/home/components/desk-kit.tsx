// Small shared pieces of the Home desk: a section heading, a day in the page's language, the month label.
import type { ReactNode } from "react";
import { format, parseISO } from "date-fns";
import { ru as ruLocale, uz as uzLocale } from "date-fns/locale";
import { useLocaleStore } from "@/i18n";
import { cn } from "@/lib/cn";
import type { MonthLabel } from "../api/bosh-api";

const locale = () => (useLocaleStore.getState().locale === "ru" ? ruLocale : uzLocale);

/** "29-noyabr" / "29 ноября"; another year's day carries its year ("1-mart 2026"). */
export const dayMonth = (iso: string, today: string = new Date().toISOString().slice(0, 10)) => {
  const day = parseISO(iso);
  const uz = useLocaleStore.getState().locale !== "ru";
  const text = format(day, uz ? "d-MMMM" : "d MMMM", { locale: locale() }).toLowerCase();
  return iso.slice(0, 4) === today.slice(0, 4) ? text : `${text} ${iso.slice(0, 4)}`;
};

/** The server's month label in the page's language. */
export const monthText = (label: MonthLabel) => (useLocaleStore.getState().locale === "ru" ? label.ru : label.uz);

/** A section's own heading on the page background (the cards under it carry their own titles). */
export function SectionTitle({ children, aside, className }: { children: ReactNode; aside?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-end justify-between gap-4", className)}>
      <h2 className="text-lg font-semibold text-ink">{children}</h2>
      {aside}
    </div>
  );
}

/** The grey circle every block's icon sits in (plain: no colour bars, no glows). */
export function IconDot({ children, tone, className }: { children: ReactNode; tone?: "bad" | "warn" | "info" | "good" | "brand"; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "grid size-9 shrink-0 place-items-center rounded-full bg-subtle text-ink-2 [&_svg]:size-[18px]",
        tone === "bad" && "text-[var(--chart-bad)]",
        tone === "warn" && "text-[var(--chart-warn)]",
        tone === "good" && "text-[var(--chart-ok)]",
        tone === "info" && "text-brand",
        tone === "brand" && "bg-brand-soft text-brand",
        className,
      )}
    >
      {children}
    </span>
  );
}
