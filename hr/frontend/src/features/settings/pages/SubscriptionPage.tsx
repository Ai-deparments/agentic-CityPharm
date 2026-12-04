import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { tEnum, useT } from "@/i18n";
import { formatDate, formatInteger, formatMoney } from "@/lib/format";
import { Badge, Button, Card, Skeleton, Tabs, TabsList, TabsTrigger, type BadgeTone } from "@/components/ui";
import { DataTable, EmptyState, KeyValueGrid, type DataTableColumn } from "@/components/shared";
import { useBillingHistory, useSubscription } from "../api/queries";
import { planById } from "../data/seed";
import type { BillingCycle, BillingRecord, BillingStatus, Plan } from "../data/types";
import { SettingsCard } from "../components/SettingsCard";
import { SettingsErrorState } from "../components/SettingsStates";
import { PickPlanDrawer } from "../components/PickPlanDrawer";
import { AmountDrawer } from "../components/AmountDrawer";

type Tab = "plan" | "history";

const STATUS_TONE: Record<BillingStatus, BadgeTone> = { UNPAID: "danger", PAID_OFF: "success", NOT_ACTIVE: "neutral" };

/** Frames 119–122 — Subscription: Plan / History tabs, Upgrade Plan → Pick a Plan → Amount of subscription → /billing/checkout. */
export function SubscriptionPage() {
  const t = useT();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab: Tab = params.get("tab") === "history" ? "history" : "plan";
  const subscription = useSubscription();
  const [pickOpen, setPickOpen] = useState(false);
  const [picked, setPicked] = useState<{ plan: Plan; cycle: BillingCycle } | null>(null);

  return (
    <SettingsCard title={t("settings.subscription.title")} actions={<Button onClick={() => setPickOpen(true)}>{t("settings.subscription.upgrade")}</Button>} bodyClassName="pt-0">
      <Tabs value={tab} onValueChange={(next) => setParams(next === "history" ? { tab: "history" } : {}, { replace: true })} className="-mt-px">
        <TabsList>
          <TabsTrigger value="plan">{t("settings.subscription.tab.plan")}</TabsTrigger>
          <TabsTrigger value="history">{t("settings.subscription.tab.history")}</TabsTrigger>
        </TabsList>
      </Tabs>
      <div className="pt-6">
        {tab === "plan" ? (
          subscription.isLoading ? (
            <Skeleton shape="block" className="h-[200px] w-full rounded-card" />
          ) : subscription.isError || !subscription.data ? (
            <SettingsErrorState onRetry={() => subscription.refetch()} />
          ) : (
            <Card variant="bordered" padding="md">
              <div className="flex items-center gap-3">
                <h3 className="text-xl font-semibold text-ink">{tEnum("settings.planId", subscription.data.planId, planById(subscription.data.planId)?.name ?? t("settings.subscription.freePlan"))}</h3>
                <Badge variant="solid" tone="success">
                  {t("common.status.active")}
                </Badge>
              </div>
              <div className="my-5 h-px bg-line" />
              <KeyValueGrid
                columns={1}
                labelWidth={272}
                className="gap-y-[18px]"
                items={[
                  { label: t("settings.subscription.currentEmployees"), value: t("settings.subscription.employeesValue", { count: formatInteger(subscription.data.employees) }) },
                  { label: t("settings.subscription.price"), value: `${formatMoney(subscription.data.price)}${subscription.data.cycle === "annual" ? t("settings.subscription.perYear") : ""}` },
                ]}
              />
            </Card>
          )
        ) : (
          <HistoryTable />
        )}
      </div>

      <PickPlanDrawer
        open={pickOpen}
        onOpenChange={setPickOpen}
        currentPlanId={subscription.data?.planId}
        onPick={(plan, cycle) => {
          setPickOpen(false);
          setPicked({ plan, cycle });
        }}
      />
      <AmountDrawer
        open={picked !== null}
        onOpenChange={(open) => !open && setPicked(null)}
        plan={picked?.plan ?? null}
        initialCycle={picked?.cycle ?? "annual"}
        onContinue={({ plan, employees, cycle }) => {
          setPicked(null);
          navigate(`/billing/checkout?plan=${plan.id}&employees=${employees}&cycle=${cycle}`);
        }}
      />
    </SettingsCard>
  );
}

function HistoryTable() {
  const t = useT();
  const history = useBillingHistory();
  const columns = useMemo<DataTableColumn<BillingRecord>[]>(
    () => [
      { id: "plan", header: t("settings.subscription.column.plan"), accessor: "plan", minWidth: 180 },
      {
        id: "status",
        header: t("common.label.status"),
        accessor: "status",
        width: 150,
        cell: (row) => (
          <Badge tone={STATUS_TONE[row.status]} fixed>
            {tEnum("settings.billingStatus", row.status)}
          </Badge>
        ),
      },
      { id: "cycle", header: t("settings.subscription.column.cycle"), accessor: "cycle", width: 180 },
      { id: "createdAt", header: t("common.label.createdDate"), accessor: "createdAt", width: 200, cell: (row) => formatDate(row.createdAt) },
      { id: "endsAt", header: t("common.label.endDate"), accessor: "endsAt", width: 180, cell: (row) => formatDate(row.endsAt) },
    ],
    [t],
  );
  if (history.isError) return <SettingsErrorState onRetry={() => history.refetch()} />;
  return (
    <DataTable
      aria-label={t("settings.subscription.historyAria")}
      columns={columns}
      data={history.data ?? []}
      loading={history.isLoading}
      skeletonRows={4}
      footer="pages"
      defaultPageSize={8}
      density="md"
      entityLabel={t("settings.subscription.entity")}
      empty={<EmptyState size="sm" title={t("settings.subscription.emptyTitle")} description={t("settings.subscription.emptyDescription")} />}
    />
  );
}
