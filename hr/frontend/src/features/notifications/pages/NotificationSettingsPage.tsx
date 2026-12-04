import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button, Card, Skeleton, Switch } from "@/components/ui";
import { EmptyState, Page, PageHeader } from "@/components/shared";
import { useT } from "@/i18n";
import { usePreferences, useSavePreferences } from "../api/hooks";
import type { NotificationPreference } from "../data/notifications";

/** Frame 127: "Notification Setting", five toggle rows, "Save Changes". */
export function NotificationSettingsPage() {
  const t = useT();
  const { data, isLoading, isError, error, refetch } = usePreferences();
  const save = useSavePreferences();
  const [draft, setDraft] = useState<NotificationPreference[] | null>(null);

  useEffect(() => {
    if (data && draft === null) setDraft(data);
  }, [data, draft]);

  const rows = draft ?? data ?? [];

  const toggle = (id: string, enabled: boolean) => setDraft((current) => (current ?? data ?? []).map((pref) => (pref.id === id ? { ...pref, enabled } : pref)));

  const submit = () => {
    if (!draft) return;
    save.mutate(draft, {
      onSuccess: (saved) => {
        setDraft(saved);
        toast.success(t("notifications.settings.saved"), {
          description: t("notifications.settings.savedHint", { enabled: saved.filter((pref) => pref.enabled).length, total: saved.length }),
        });
      },
      onError: (err) => toast.error(t("notifications.settings.saveError"), { description: err.message }),
    });
  };

  return (
    <Page>
      <PageHeader title={t("notifications.settings.title")} subtitle={t("notifications.settings.subtitle")} />
      <Card padding="lg">
        {isLoading ? (
          <div className="flex flex-col gap-6" aria-busy="true" aria-label={t("notifications.settings.loading")}>
            {[0, 1, 2, 3, 4].map((key) => (
              <div key={key} className="flex items-center justify-between gap-6 rounded-card border border-line px-6 py-7">
                <div className="flex-1">
                  <Skeleton className="h-4 w-48" />
                  <Skeleton className="mt-3.5 h-3.5 w-2/3" />
                </div>
                <Skeleton className="h-6 w-11" />
              </div>
            ))}
          </div>
        ) : isError ? (
          <EmptyState
            framed
            title={t("notifications.settings.loadError")}
            description={error instanceof Error ? error.message : t("common.state.error")}
            action={
              <Button variant="secondary" onClick={() => void refetch()}>
                {t("common.action.tryAgain")}
              </Button>
            }
          />
        ) : (
          <form
            noValidate
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <ul className="flex flex-col gap-6">
              {rows.map((pref) => (
                <li key={pref.id} className="flex items-center justify-between gap-6 rounded-card border border-line px-6 py-7">
                  <div className="min-w-0">
                    <h3 className="text-xl font-semibold text-ink" id={`pref-${pref.id}-title`}>
                      {pref.title}
                    </h3>
                    <p className="mt-2.5 text-sm font-medium text-ink-2" id={`pref-${pref.id}-desc`}>
                      {pref.description}
                    </p>
                  </div>
                  <Switch aria-label={pref.title} aria-describedby={`pref-${pref.id}-desc`} checked={pref.enabled} onCheckedChange={(on) => toggle(pref.id, on)} />
                </li>
              ))}
            </ul>
            <div className="mt-6">
              <Button type="submit" loading={save.isPending}>
                {t("common.action.saveChanges")}
              </Button>
            </div>
          </form>
        )}
      </Card>
    </Page>
  );
}
