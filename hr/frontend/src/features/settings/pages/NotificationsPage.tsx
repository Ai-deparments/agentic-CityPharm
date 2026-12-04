import { useEffect, useState } from "react";
import { toast } from "sonner";
import { useT } from "@/i18n";
import { Button, Card, Switch } from "@/components/ui";
import { useNotificationPreferences, useSaveNotificationPreferences } from "../api/queries";
import type { NotificationPreference } from "../data/types";
import { SettingsCard } from "../components/SettingsCard";
import { CardListSkeleton, SettingsErrorState } from "../components/SettingsStates";

/** Frame 125 — notification preference toggles + Save. */
export function NotificationsPage() {
  const t = useT();
  const prefs = useNotificationPreferences();
  const save = useSaveNotificationPreferences();
  const [draft, setDraft] = useState<NotificationPreference[]>([]);

  useEffect(() => {
    if (prefs.data) setDraft(prefs.data);
  }, [prefs.data]);

  const toggle = (id: string, enabled: boolean) => setDraft((rows) => rows.map((r) => (r.id === id ? { ...r, enabled } : r)));

  const submit = () =>
    save.mutate(draft, {
      onSuccess: () => toast.success(t("settings.notifications.toast.saved")),
      onError: () => {
        toast.error(t("settings.notifications.toast.failed"));
        if (prefs.data) setDraft(prefs.data);
      },
    });

  return (
    <SettingsCard title={t("settings.notifications.title")}>
      {prefs.isLoading ? (
        <CardListSkeleton count={4} height={92} />
      ) : prefs.isError ? (
        <SettingsErrorState onRetry={() => prefs.refetch()} />
      ) : (
        <div className="flex flex-col gap-7">
          <ul className="flex flex-col gap-6">
            {draft.map((pref) => (
              <li key={pref.id}>
                <Card variant="bordered" padding="md" className="flex items-center justify-between gap-6 py-5">
                  <div className="min-w-0">
                    <h3 className="text-base font-semibold text-ink">{pref.title}</h3>
                    <p className="mt-1.5 text-sm font-medium text-ink-2">{pref.description}</p>
                  </div>
                  <Switch aria-label={pref.title} checked={pref.enabled} onCheckedChange={(on) => toggle(pref.id, on)} />
                </Card>
              </li>
            ))}
          </ul>
          <div>
            <Button onClick={submit} loading={save.isPending} className="min-w-[180px]">
              {t("common.action.save")}
            </Button>
          </div>
        </div>
      )}
    </SettingsCard>
  );
}
