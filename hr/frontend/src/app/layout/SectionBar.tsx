// The head of every section's page (ux-0412): the section's name and one plain sentence of what is done here, the way
// to its settings («Bu boʻlim sozlamalari»), and its pages as large tabs that wrap instead of scrolling. All of it comes
// from app/nav.ts, so a new page is one line there. Home has its own head; pages outside the menu have none.
import { Link, useLocation } from "react-router";
import { Settings } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { OWN_HEAD_SECTIONS, activeTab, isPathUnder, sectionFor } from "../nav";
import { useNav } from "../use-nav";
import { focusRing } from "./styles";

const pill =
  "inline-flex min-h-11 items-center gap-2 rounded-xl px-4 py-2 text-base font-semibold leading-tight transition-colors duration-150";

export function SectionBar() {
  const t = useT();
  const nav = useNav();
  const { pathname } = useLocation();
  const section = sectionFor(pathname, [...nav.main, ...nav.bottom]);
  if (!section || OWN_HEAD_SECTIONS.has(section.id)) return null;

  const tab = activeTab(section, pathname);
  const Icon = section.icon;
  const settingsPath = section.settings?.split("#")[0];
  const onSettings = Boolean(section.settings) && (tab === null || (settingsPath !== "/settings" && isPathUnder(pathname, settingsPath ?? "")));

  return (
    <div className="px-8 pt-8 max-sm:px-4 max-sm:pt-6">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
        <div className="flex min-w-0 items-start gap-3">
          <span aria-hidden className="mt-0.5 grid size-11 shrink-0 place-items-center rounded-xl bg-surface text-brand shadow-card">
            <Icon size={24} strokeWidth={1.75} />
          </span>
          <div className="min-w-0">
            <p className="text-2xl font-bold leading-tight text-ink">{section.label}</p>
            {section.hint ? <p className="mt-1 max-w-[60ch] text-base leading-snug text-ink-2">{section.hint}</p> : null}
          </div>
        </div>
        {section.settings ? (
          <Link
            to={section.settings}
            aria-current={onSettings ? "page" : undefined}
            className={cn(
              pill,
              "shrink-0 border",
              onSettings ? "border-primary bg-primary text-primary-fg" : "border-line-strong bg-surface text-ink hover:bg-subtle",
              focusRing,
            )}
          >
            <Settings size={20} strokeWidth={1.75} aria-hidden />
            {t("shell.section.settings")}
          </Link>
        ) : null}
      </div>

      {section.tabs.length > 1 ? (
        <nav aria-label={t("shell.section.pages", { section: section.label })} className="mt-5">
          <ul className="flex flex-wrap gap-2">
            {section.tabs.map((item) => {
              const current = tab?.to === item.to;
              const className = cn(
                pill,
                "border",
                current ? "border-primary bg-primary text-primary-fg" : "border-line bg-surface text-ink hover:border-line-strong hover:bg-subtle",
                focusRing,
              );
              return (
                <li key={item.to}>
                  {item.external ? (
                    <a href={item.to} className={className}>{item.label}</a>
                  ) : (
                    <Link to={item.to} aria-current={current ? "page" : undefined} className={className}>
                      {item.label}
                    </Link>
                  )}
                </li>
              );
            })}
          </ul>
        </nav>
      ) : null}
    </div>
  );
}
