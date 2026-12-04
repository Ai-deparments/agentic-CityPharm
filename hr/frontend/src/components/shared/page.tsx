import { forwardRef, type HTMLAttributes, type ReactNode } from "react";
import { Link, useInRouterContext, useLocation } from "react-router";
import { ChevronLeft } from "lucide-react";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import { Breadcrumb, type BreadcrumbItem } from "@/components/ui/breadcrumb";
import { OWN_HEAD_SECTIONS, activeTab, sectionFor } from "@/app/nav";

export interface PageProps extends HTMLAttributes<HTMLDivElement> {}

/** Content wrapper every page starts with: 32 px padding (16 on a phone), 24 px vertical rhythm, full width. */
export const Page = forwardRef<HTMLDivElement, PageProps>(function Page({ className, ...props }, ref) {
  return <div ref={ref} className={cn("flex w-full min-w-0 flex-col gap-6 p-8 max-sm:px-4 max-sm:py-6", className)} {...props} />;
});

export interface PageHeaderProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  title: ReactNode;
  /** Gray line under the title. Ignored when `breadcrumb` is set. */
  subtitle?: ReactNode;
  breadcrumb?: readonly BreadcrumbItem[];
  /** Shows the gray back chevron before the title (detail pages, frame 23). */
  backTo?: string;
  onBack?: () => void;
  /** Right-aligned slot: search, buttons, view switch. */
  actions?: ReactNode;
}

const norm = (text: string) => text.trim().toLocaleLowerCase();

/** What the shell's SectionBar already shows above the page: the section's name (with its one-line hint) and its open
 *  tab's name. */
function useShownAbove(): { section: string | null; tab: string | null } {
  const inRouter = useInRouterContext();
  // the same branch on every render (a page is inside the router or never), so the hooks keep their order
  const pathname = inRouter ? useLocation().pathname : null;
  if (pathname === null) return { section: null, tab: null };
  const section = sectionFor(pathname);
  if (!section || OWN_HEAD_SECTIONS.has(section.id)) return { section: null, tab: null };
  const tab = activeTab(section, pathname);
  return { section: norm(section.label), tab: tab ? norm(tab.label) : null };
}

/** Title 24 bold + subtitle or breadcrumb, optional back chevron, actions on the right. Use on the page background or as the first row inside a Card.
 *  When the title only repeats what the SectionBar above already says (the section's or the open tab's name), it is
 *  kept for screen readers but not drawn twice; on a section's own page (title = section) its subtitle gives way to the
 *  section's hint (ux-0412). */
export function PageHeader({ title, subtitle, breadcrumb, backTo, onBack, actions, className, ...props }: PageHeaderProps) {
  const above = useShownAbove();
  const plain = typeof title === "string" && !backTo && !onBack ? norm(title) : null;
  const repeated = plain !== null && (plain === above.section || plain === above.tab);
  // the section's own page: the SectionBar's hint already says what is done here, so the page's subtitle is not repeated
  if (plain !== null && plain === above.section) subtitle = undefined;
  if (repeated && !subtitle && !breadcrumb && !actions) return <h1 className="sr-only">{title}</h1>;
  // 44 px to hit (ux-0412: the people who use this are not quick with a mouse)
  const backClass = "-ml-2.5 grid size-11 shrink-0 place-items-center rounded-xl text-ink-2 transition-colors duration-150 hover:bg-subtle hover:text-ink";
  const backIcon = <ChevronLeft className="size-6" strokeWidth={2} aria-hidden />;
  return (
    <div className={cn("flex flex-wrap items-center justify-between gap-x-6 gap-y-4", className)} {...props}>
      <div className="min-w-0">
        <div className="flex items-center gap-1.5">
          {backTo ? (
            <Link to={backTo} aria-label={t("common.action.back")} className={backClass}>
              {backIcon}
            </Link>
          ) : onBack ? (
            <button type="button" onClick={onBack} aria-label={t("common.action.back")} className={backClass}>
              {backIcon}
            </button>
          ) : null}
          <h1 className={repeated ? "sr-only" : "text-2xl font-bold text-ink"}>{title}</h1>
        </div>
        {breadcrumb ? (
          <Breadcrumb items={breadcrumb} className="mt-2.5" />
        ) : subtitle ? (
          <p className={cn("text-sm font-medium text-ink-2", !repeated && "mt-2.5")}>{subtitle}</p>
        ) : null}
      </div>
      {actions ? <div className="flex max-w-full flex-wrap items-center gap-4 [&>*]:max-w-full">{actions}</div> : null}
    </div>
  );
}

export interface FormGridProps extends HTMLAttributes<HTMLDivElement> {
  /** Number of equal columns. Default 1 (narrow drawer). Use 2 or 3 in wide drawers. */
  columns?: 1 | 2 | 3 | 4;
}

const COLUMNS = { 1: "grid-cols-1", 2: "grid-cols-1 sm:grid-cols-2", 3: "grid-cols-1 sm:grid-cols-3", 4: "grid-cols-2 lg:grid-cols-4" } as const;

/** Form layout with the reference spacing: 28 px between rows, 24 px between columns. Children can span with `className="col-span-full"`. */
export function FormGrid({ columns = 1, className, ...props }: FormGridProps) {
  return <div className={cn("grid items-start gap-x-6 gap-y-7", COLUMNS[columns], className)} {...props} />;
}

export interface SplitLayoutProps extends HTMLAttributes<HTMLDivElement> {
  /** Left column: SectionNav or a profile card. */
  aside: ReactNode;
  /** Width of the left column in px. Default 300 (settings); use 292 for the employee profile card. */
  asideWidth?: number;
}

/** Settings / detail split: narrow card left, content right (patterns C and D). Stacks below 1024 px. */
export function SplitLayout({ aside, asideWidth = 300, className, children, ...props }: SplitLayoutProps) {
  return (
    <div className={cn("flex flex-col items-start gap-6 lg:flex-row", className)} {...props}>
      <div className="w-full shrink-0 lg:w-[var(--aside-width)]" style={{ "--aside-width": `${asideWidth}px` } as React.CSSProperties}>
        {aside}
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-6 self-stretch">{children}</div>
    </div>
  );
}
