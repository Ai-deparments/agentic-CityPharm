import { RefreshCw } from "lucide-react";
import { useT } from "@/i18n";
import { Button, Skeleton } from "@/components/ui";
import { EmptyState } from "@/components/shared";

/** Error state for a settings section whose query failed. */
export function SettingsErrorState({ onRetry, message }: { onRetry: () => void; message?: string }) {
  const t = useT();
  return (
    <EmptyState
      size="sm"
      title={t("settings.state.loadFailedTitle")}
      description={message ?? t("settings.state.loadFailedDescription")}
      action={
        <Button variant="secondary" size="sm" leadingIcon={<RefreshCw />} onClick={onRetry}>
          {t("common.action.tryAgain")}
        </Button>
      }
    />
  );
}

/** Skeleton for a stack of bordered cards (offices, schedules, integrations). */
export function CardListSkeleton({ count = 2, height = 220 }: { count?: number; height?: number }) {
  return (
    <div className="flex flex-col gap-6" aria-busy>
      {Array.from({ length: count }).map((_, i) => (
        <Skeleton key={i} shape="block" className="w-full rounded-card" style={{ height }} />
      ))}
    </div>
  );
}

/** Skeleton for a vertical form: label + control pairs and a button. */
export function FormSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="flex flex-col gap-7" aria-busy>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="flex flex-col gap-2.5">
          <Skeleton className="h-3.5 w-32" />
          <Skeleton shape="block" className="h-[52px] w-full" />
        </div>
      ))}
      <Skeleton shape="block" className="h-14 w-[166px]" />
    </div>
  );
}
