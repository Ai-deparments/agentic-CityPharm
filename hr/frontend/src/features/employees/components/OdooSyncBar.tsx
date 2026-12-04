// The line above the employees list (02.12): when HR last synced with Odoo, what it did or why it failed, and «sync
// now» for the owner / HR (GET/POST /api/hr/tuzilma/sync). The hourly timer runs the same sync. Hidden for an account
// that may not see it (403) and while Odoo is not connected for one that may not connect it.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { get, HttpError, post } from "@/lib/http";
import { formatDateTime } from "@/lib/format";
import { tEnum, useT } from "@/i18n";
import { Button } from "@/components/ui";
import { cn } from "@/lib/cn";

interface SyncResult { created?: number; updated?: number; archived?: number; employees?: number }
export interface OdooSyncStatus {
  configured: boolean;
  running: boolean;
  lastAt: string | null;
  lastOk: boolean | null;
  lastTrigger: string;
  lastOkAt: string | null;
  result: SyncResult;
  error: string;
  errorCode: string;
  canSync: boolean;
}

const KEY = ["hr", "odoo-sync"];

export function OdooSyncBar() {
  const t = useT();
  const client = useQueryClient();
  const status = useQuery({ queryKey: KEY, queryFn: () => get<OdooSyncStatus>("tuzilma/sync"), retry: false, staleTime: 30_000 });
  const run = useMutation({
    mutationFn: () => post<OdooSyncStatus>("tuzilma/sync"),
    onSuccess: (st) => {
      client.setQueryData(KEY, st);
      void client.invalidateQueries();
      toast.success(t("common.odooSync.done"));
    },
    onError: (error) => {
      void client.invalidateQueries({ queryKey: KEY });
      const code = error instanceof HttpError ? error.code : "";
      toast.error(tEnum("common.odooSync.error", code, error instanceof Error ? error.message : String(error)));
    },
  });

  const st = status.data;
  // shown only once Odoo is set up for this company: a company on another accounting system never sees an Odoo bar
  if (!st || !st.configured) return null;
  const result = st.result ?? {};
  const changed = (result.created ?? 0) + (result.updated ?? 0) + (result.archived ?? 0);
  const busy = run.isPending || st.running;
  const failed = st.lastOk === false;

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-line bg-subtle px-4 py-3 text-sm" aria-live="polite">
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="font-semibold text-ink">
          {t("common.odooSync.title")} <span className="font-normal text-ink-3">· {t("common.odooSync.auto")}</span>
        </span>
        {!st.configured ? (
          <span className="text-ink-3">{t("common.odooSync.notConfigured")}</span>
        ) : busy ? (
          <span className="text-ink-3">{t("common.odooSync.running")}</span>
        ) : !st.lastAt ? (
          <span className="text-ink-3">{t("common.odooSync.never")}</span>
        ) : (
          <span className={cn(failed ? "text-danger" : "text-ink-2")}>
            {t("common.odooSync.last", { at: formatDateTime(st.lastAt) })} —{" "}
            {failed
              ? t("common.odooSync.failed", { error: tEnum("common.odooSync.error", st.errorCode, st.error) })
              : changed
                ? t("common.odooSync.result", { created: result.created ?? 0, updated: result.updated ?? 0, archived: result.archived ?? 0 })
                : t("common.odooSync.nothing")}
            {failed && st.lastOkAt ? <span className="text-ink-3"> · {t("common.odooSync.lastOk", { at: formatDateTime(st.lastOkAt) })}</span> : null}
          </span>
        )}
      </div>
      {st.canSync && st.configured ? (
        <Button variant="secondary" size="sm" leadingIcon={<RefreshCw />} loading={busy} onClick={() => run.mutate()}>
          {t("common.odooSync.now")}
        </Button>
      ) : null}
    </div>
  );
}
