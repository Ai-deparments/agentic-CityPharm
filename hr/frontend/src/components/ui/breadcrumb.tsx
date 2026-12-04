import { Fragment, type ReactNode } from "react";
import { Link } from "react-router";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";

export interface BreadcrumbItem {
  label: ReactNode;
  /** Router path. The last item is never a link. */
  to?: string;
  onClick?: () => void;
}

export interface BreadcrumbProps {
  items: readonly BreadcrumbItem[];
  className?: string;
}

/** Gray parents, ">" separators, dark current page. */
export function Breadcrumb({ items, className }: BreadcrumbProps) {
  const t = useT();
  return (
    <nav aria-label={t("components.breadcrumb.label")} className={className}>
      <ol className="flex flex-wrap items-center gap-2.5 text-sm font-medium">
        {items.map((item, index) => {
          const last = index === items.length - 1;
          const linkClass = "rounded-sm text-ink-2 transition-colors duration-150 hover:text-ink";
          return (
            <Fragment key={index}>
              <li className={cn(last && "text-ink")} aria-current={last ? "page" : undefined}>
                {!last && item.to ? (
                  <Link to={item.to} className={linkClass}>
                    {item.label}
                  </Link>
                ) : !last && item.onClick ? (
                  <button type="button" onClick={item.onClick} className={linkClass}>
                    {item.label}
                  </button>
                ) : (
                  <span className={cn(!last && "text-ink-2")}>{item.label}</span>
                )}
              </li>
              {!last ? (
                <li aria-hidden className="text-ink">
                  <ChevronRight className="size-4" strokeWidth={2} />
                </li>
              ) : null}
            </Fragment>
          );
        })}
      </ol>
    </nav>
  );
}
