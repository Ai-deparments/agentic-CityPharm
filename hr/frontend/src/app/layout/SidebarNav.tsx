// Sidebar rows (ux-0412): one row per section — icon and words always, 48 px high, 16 px text. The open section is
// filled with the brand colour; its pages are tabs at the top of the page (SectionBar), not a fold-out list here.
import { Link } from "react-router";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import { sectionFor, sectionHome, type NavSection } from "../nav";
import { useNavBadge } from "../nav-badges";
import { focusRing } from "./styles";

function Badge({ value, current }: { value: number; current: boolean }) {
  return (
    <span
      className={cn(
        "ml-auto flex h-7 min-w-7 shrink-0 items-center justify-center rounded-full px-2 text-sm font-bold leading-none",
        current ? "bg-surface text-ink" : "bg-danger text-white",
      )}
    >
      {value}
      <span className="sr-only"> {t("shell.sidebar.unread")}</span>
    </span>
  );
}

interface SectionRowProps {
  section: NavSection;
  /** Every section the account sees, to tell which one the current page belongs to. */
  sections: readonly NavSection[];
  pathname: string;
  onNavigate?: () => void;
}

export function SectionRow({ section, sections, pathname, onNavigate }: SectionRowProps) {
  const badge = useNavBadge(section);
  const Icon = section.icon;
  const isCurrent = sectionFor(pathname, sections)?.id === section.id;
  return (
    <li>
      <Link
        to={sectionHome(section)}
        onClick={onNavigate}
        aria-current={isCurrent ? "page" : undefined}
        className={cn(
          "group flex min-h-12 w-full items-center gap-3 rounded-xl px-3 py-2 text-base leading-tight transition-colors duration-150",
          isCurrent ? "bg-brand-nav font-bold text-[var(--brand-on)]" : "font-semibold text-ink hover:bg-subtle",
          focusRing,
        )}
      >
        <Icon
          size={22}
          strokeWidth={1.75}
          className={cn("shrink-0", isCurrent ? "text-[var(--brand-on)]" : "text-ink-2 group-hover:text-ink")}
        />
        <span className="min-w-0 flex-1">{section.label}</span>
        {badge !== undefined && <Badge value={badge} current={isCurrent} />}
      </Link>
    </li>
  );
}
