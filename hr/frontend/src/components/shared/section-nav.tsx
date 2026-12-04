import type { ReactNode } from "react";
import { Link } from "react-router";
import { cn } from "@/lib/cn";
import { t } from "@/i18n";
import { Card } from "@/components/ui/card";

export interface SectionNavItem<V extends string = string> {
  value: V;
  label: ReactNode;
  icon?: ReactNode;
  /** Router path. When set the item is a link. */
  to?: string;
  /** Right-aligned extra (count, badge). */
  trailing?: ReactNode;
  disabled?: boolean;
}

export interface SectionNavProps<V extends string = string> {
  items: readonly SectionNavItem<V>[];
  /** Active item. */
  value: V;
  onValueChange?: (value: V) => void;
  /** Render without the surrounding Card (when it already sits inside one). */
  bare?: boolean;
  className?: string;
  "aria-label"?: string;
}

/** Vertical settings navigation card: icon + label; active = subtle pill, green icon, slight indent (frames 40, 98, 118). */
export function SectionNav<V extends string = string>({ items, value, onValueChange, bare = false, className, ...aria }: SectionNavProps<V>) {
  const list = (
    <nav aria-label={aria["aria-label"] ?? t("components.sectionNav.label")} className={cn("flex flex-col gap-4", bare && className)}>
      {items.map((item) => {
        const active = item.value === value;
        const classes = cn(
          "group/nav flex min-h-14 w-full items-center rounded-sm px-2.5 py-2 text-left text-base font-semibold text-ink outline-none",
          "transition-colors duration-150 ease-out focus-visible:shadow-focus",
          active ? "bg-subtle" : "hover:bg-subtle/60",
          item.disabled && "pointer-events-none opacity-45",
        );
        const inner = (
          <span className={cn("flex min-w-0 flex-1 items-center gap-3 transition-transform duration-200 ease-out", active && "translate-x-4")}>
            {item.icon ? (
              <span className={cn("inline-flex shrink-0 transition-colors duration-150 [&_svg]:size-5 [&_svg]:stroke-[1.5]", active ? "text-brand" : "text-icon")}>
                {item.icon}
              </span>
            ) : null}
            <span className="min-w-0 leading-tight">{item.label}</span>
            {item.trailing ? <span className={cn("ml-auto shrink-0", active && "mr-4")}>{item.trailing}</span> : null}
          </span>
        );
        return item.to ? (
          <Link key={item.value} to={item.to} aria-current={active ? "page" : undefined} className={classes} onClick={() => onValueChange?.(item.value)}>
            {inner}
          </Link>
        ) : (
          <button key={item.value} type="button" aria-current={active ? "page" : undefined} className={classes} onClick={() => onValueChange?.(item.value)}>
            {inner}
          </button>
        );
      })}
    </nav>
  );
  if (bare) return list;
  return (
    <Card padding="md" className={className}>
      {list}
    </Card>
  );
}
