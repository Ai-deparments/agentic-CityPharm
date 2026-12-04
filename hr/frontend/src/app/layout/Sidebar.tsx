// Application sidebar (ux-0412): always open on a desktop, an off-canvas panel under 1024 px. One flat list of sections
// with icon and words; help and settings below it, then the language and the theme. No fold-out groups and no icon-only
// rail: what a row is called is always written on it. Width in rem, so «Katta shrift» widens it with its text.
import { Link, useLocation } from "react-router";
import { X } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { useBrand } from "@/lib/brand";
import { HOME_PATH } from "../nav";
import { useNav } from "../use-nav";
import { LogoMark } from "./icons";
import { SectionRow } from "./SidebarNav";
import { LangSwitch } from "./LangSwitch";
import { TextSizeButton } from "./TextSizeButton";
import { ThemeSwitch } from "./ThemeSwitch";
import { focusRing } from "./styles";

interface SidebarContentProps {
  /** "docked" = desktop column, "drawer" = off-canvas panel under 1024 px. */
  variant: "docked" | "drawer";
  onNavigate?: () => void;
}

function SidebarContent({ variant, onNavigate }: SidebarContentProps) {
  const nav = useNav();
  const t = useT();
  const brand = useBrand();
  const { pathname } = useLocation();
  const sections = [...nav.main, ...nav.bottom];

  return (
    <div className="flex h-full w-full flex-col overflow-y-auto px-4 pb-5">
      <div className="flex h-20 shrink-0 items-center gap-2 px-2">
        <Link
          to={HOME_PATH}
          onClick={onNavigate}
          aria-label={t("shell.sidebar.home")}
          className={cn("flex min-w-0 items-center gap-3 rounded-lg", focusRing)}
        >
          <LogoMark className="text-brand-nav" />
          <span className="min-w-0 truncate whitespace-nowrap text-lg font-bold leading-none tracking-[-0.02em] text-ink">{brand.name}</span>
        </Link>
        {variant === "drawer" && (
          <button
            type="button"
            onClick={onNavigate}
            className={cn(
              "-mr-1 ml-auto flex h-11 shrink-0 items-center gap-1.5 rounded-xl px-3 text-base font-semibold text-ink transition-colors duration-150 hover:bg-subtle",
              focusRing,
            )}
          >
            <X size={22} strokeWidth={1.75} aria-hidden="true" />
            {t("shell.sidebar.close")}
          </button>
        )}
      </div>

      <nav aria-label={t("shell.sidebar.main")} className="shrink-0">
        <ul className="flex flex-col gap-1">
          {nav.main.map((section) => (
            <SectionRow key={section.id} section={section} sections={sections} pathname={pathname} onNavigate={onNavigate} />
          ))}
        </ul>
      </nav>

      <nav aria-label={t("shell.sidebar.support")} className="mt-auto shrink-0 border-t border-line pt-3">
        <ul className="flex flex-col gap-1">
          {nav.bottom.map((section) => (
            <SectionRow key={section.id} section={section} sections={sections} pathname={pathname} onNavigate={onNavigate} />
          ))}
        </ul>
      </nav>

      <LangSwitch className="mt-4 shrink-0" />
      <ThemeSwitch className="mt-2 shrink-0" />
      {variant === "drawer" && <TextSizeButton wide className="mt-2 sm:hidden" />}
    </div>
  );
}

/** Desktop sidebar: a fixed column, always open. */
export function Sidebar() {
  return (
    <aside className="relative z-30 h-full w-72 shrink-0 border-r border-line bg-surface">
      <SidebarContent variant="docked" />
    </aside>
  );
}

/** Sidebar body for the off-canvas panel. */
export function DrawerSidebar({ onNavigate }: { onNavigate: () => void }) {
  return (
    <div className="h-full w-80 max-w-[88vw] overflow-hidden border-r border-line bg-surface">
      <SidebarContent variant="drawer" onNavigate={onNavigate} />
    </div>
  );
}
