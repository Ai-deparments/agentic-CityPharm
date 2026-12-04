import { NavLink } from "react-router";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";

export interface TabItem { to: string; label: string; Icon: LucideIcon; badge?: number; end?: boolean }

export function TabBar({ tabs }: { tabs: TabItem[] }) {
  return (
    <nav aria-label={t("app.sections")} className={cn("safe-bottom grid border-t border-line bg-surface px-1 pt-1.5", tabs.length === 5 ? "grid-cols-5" : tabs.length === 4 ? "grid-cols-4" : tabs.length === 2 ? "grid-cols-2" : "grid-cols-3")}>
      {tabs.map(({ to, label, Icon, badge, end }) => (
        <NavLink key={to} to={to} end={end} replace className={({ isActive }) => cn("press group flex min-h-14 flex-col items-center justify-center gap-1 text-[12px] font-semibold", isActive ? "text-ink" : "text-ink-3")}>
          {/* the active tab: the icon on a flat brand-tinted pill (no glow, no gradient) */}
          <span className="relative grid h-8 w-14 place-items-center rounded-full transition-colors duration-150 group-aria-[current=page]:bg-brand-soft group-aria-[current=page]:text-brand">
            <Icon size={22} strokeWidth={1.8} aria-hidden />
            {badge ? (
              <span className="absolute -top-1 right-1.5 grid h-[18px] min-w-[18px] place-items-center rounded-full bg-danger px-1 text-[10px] font-bold text-white">{badge}</span>
            ) : null}
          </span>
          <span className="max-w-full truncate px-0.5">{label}</span>
        </NavLink>
      ))}
    </nav>
  );
}
