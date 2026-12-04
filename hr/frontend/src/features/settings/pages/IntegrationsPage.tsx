import { useMemo, useState } from "react";
import { toast } from "sonner";
import { tEnum, useT } from "@/i18n";
import { Blocks } from "lucide-react";
import { Badge, Card, Select, Switch } from "@/components/ui";
import { ConfirmDialog, EmptyState } from "@/components/shared";
import { useIntegrations, useToggleIntegration } from "../api/queries";
import { INTEGRATION_CATEGORIES } from "../data/seed";
import type { Integration, IntegrationCategory } from "../data/types";
import { SettingsCard } from "../components/SettingsCard";
import { CardListSkeleton, SettingsErrorState } from "../components/SettingsStates";
import { IntegrationLogo } from "../components/IntegrationLogo";

/** Frames 117–118 — integration cards with a category select and connect / disconnect toggles. */
export function IntegrationsPage() {
  const t = useT();
  const categoryOptions = useMemo(() => INTEGRATION_CATEGORIES.map((value) => ({ value, label: tEnum("settings.integrationCategory", value) })), []);
  const [category, setCategory] = useState<IntegrationCategory>("ats");
  const integrations = useIntegrations();
  const toggle = useToggleIntegration();
  const [disconnecting, setDisconnecting] = useState<Integration | null>(null);

  const visible = useMemo(() => (integrations.data ?? []).filter((i) => i.category === category), [integrations.data, category]);

  const connect = (integration: Integration) =>
    toggle.mutate(
      { id: integration.id, connected: true },
      { onSuccess: () => toast.success(t("settings.integrations.toast.connected", { name: integration.name })), onError: () => toast.error(t("settings.integrations.toast.connectFailed", { name: integration.name })) },
    );

  const confirmDisconnect = () => {
    if (!disconnecting) return;
    toggle.mutate(
      { id: disconnecting.id, connected: false },
      {
        onSuccess: () => {
          toast.success(t("settings.integrations.toast.disconnected", { name: disconnecting.name }));
          setDisconnecting(null);
        },
        onError: () => toast.error(t("settings.integrations.toast.disconnectFailed", { name: disconnecting.name })),
      },
    );
  };

  return (
    <SettingsCard
      title={t("settings.integrations.title")}
      actions={<Select aria-label={t("settings.integrations.categoryAria")} options={categoryOptions} value={category} onValueChange={setCategory} className="w-[300px]" />}
    >
      {integrations.isLoading ? (
        <CardListSkeleton count={2} height={160} />
      ) : integrations.isError ? (
        <SettingsErrorState onRetry={() => integrations.refetch()} />
      ) : visible.length > 0 ? (
        <div className="flex flex-col gap-6">
          {visible.map((integration) => (
            <Card key={integration.id} variant="bordered" padding="md" className="flex items-start gap-6">
              <IntegrationLogo integration={integration} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-3">
                  <h3 className="text-lg font-semibold text-ink">{integration.name}</h3>
                  <Badge tone="neutral">{integration.tag}</Badge>
                </div>
                <p className="mt-4 text-sm font-medium leading-6 text-ink-2">{integration.description}</p>
              </div>
              <Switch
                aria-label={t(integration.connected ? "settings.integrations.connectedAria" : "settings.integrations.disconnectedAria", { name: integration.name })}
                checked={integration.connected}
                disabled={toggle.isPending && toggle.variables?.id === integration.id}
                onCheckedChange={(on) => (on ? connect(integration) : setDisconnecting(integration))}
              />
            </Card>
          ))}
        </div>
      ) : (
        <EmptyState
          illustration={<Blocks className="size-12 text-ink-3" strokeWidth={1.25} />}
          title={t("settings.integrations.emptyTitle")}
          description={t("settings.integrations.emptyDescription")}
        />
      )}
      <ConfirmDialog
        open={disconnecting !== null}
        onOpenChange={(open) => !open && setDisconnecting(null)}
        tone="primary"
        hideIcon
        title={t("settings.integrations.disconnectTitle", { name: disconnecting?.name ?? t("settings.integrations.thisIntegration") })}
        description={t("settings.integrations.disconnectDescription")}
        confirmLabel={t("settings.integrations.disconnect")}
        cancelLabel={t("common.confirm.cancel")}
        loading={toggle.isPending}
        onConfirm={confirmDisconnect}
      />
    </SettingsCard>
  );
}
