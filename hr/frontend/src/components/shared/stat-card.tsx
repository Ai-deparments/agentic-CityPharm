import type { HTMLAttributes, ReactNode } from "react";
import { Info } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT } from "@/i18n";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { Tooltip } from "@/components/ui/tooltip";

export interface StatCardProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  title: ReactNode;
  value: ReactNode;
  /** Tooltip text of the info icon. Omit to hide the icon. */
  info?: ReactNode;
  /** compact = 16 px title over a gray value (frames 32, 45). kpi = big 32 px number with optional icon and delta (Home). */
  variant?: "compact" | "kpi";
  /** kpi only: icon in a gray circle above the number. */
  icon?: ReactNode;
  /** kpi only: node next to the number, e.g. `<Badge tone="success" caps={false}>+25,5%</Badge>`. */
  delta?: ReactNode;
  loading?: boolean;
}

export function StatCard({ title, value, info, variant = "compact", icon, delta, loading = false, className, ...props }: StatCardProps) {
  const t = useT();
  const infoIcon = info ? (
    <Tooltip content={info}>
      <button type="button" aria-label={t("components.statCard.info")} className="grid size-6 shrink-0 place-items-center rounded-full text-icon transition-colors duration-150 hover:text-ink-2">
        <Info className="size-[18px]" strokeWidth={1.5} />
      </button>
    </Tooltip>
  ) : null;

  if (variant === "kpi") {
    return (
      <Card padding="md" className={cn("flex flex-col", className)} {...props}>
        <div className="flex items-start justify-between">
          {icon ? <span className="grid size-12 place-items-center rounded-full bg-subtle text-ink [&_svg]:size-5 [&_svg]:stroke-[1.5]">{icon}</span> : <span />}
          {infoIcon}
        </div>
        {loading ? (
          <Skeleton className="mt-6 h-8 w-28" />
        ) : (
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <span className="text-[32px] font-bold leading-10 tabular-nums text-ink">{value}</span>
            {delta}
          </div>
        )}
        <p className="mt-3 text-sm font-semibold text-ink">{title}</p>
      </Card>
    );
  }

  return (
    <Card padding="none" className={cn("px-6 py-5", className)} {...props}>
      <div className="flex items-center justify-between gap-3">
        <p className="truncate text-base font-semibold text-ink">{title}</p>
        {infoIcon}
      </div>
      {loading ? <Skeleton className="mt-4 h-3 w-20" /> : <p className="mt-2.5 text-sm font-medium text-ink-2">{value}</p>}
    </Card>
  );
}
