import { Skeleton } from "@/components/ui";
import { t } from "@/i18n";
import type { SummaryItem } from "../data/types";

/** Quiet one-line summary of the filtered dataset, recomputed with every filter change. Not in the reference; kept deliberately light. */
export function ReportSummary({ items, loading }: { items: readonly SummaryItem[] | undefined; loading: boolean }) {
  if (loading && !items) {
    return (
      <div className="flex gap-8" aria-busy aria-label={t("common.state.loading")}>
        <Skeleton className="w-28" />
        <Skeleton className="w-24" />
        <Skeleton className="w-32" />
      </div>
    );
  }
  if (!items?.length) return null;
  return (
    <dl className="flex flex-wrap items-center gap-x-8 gap-y-2 text-sm font-medium text-ink-2" aria-label={t("reports.page.summaryAria")}>
      {items.map((item) => (
        <div key={item.label} className="flex items-baseline gap-2">
          <dt>{item.label}</dt>
          <dd className="font-bold tabular-nums text-ink">{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}
