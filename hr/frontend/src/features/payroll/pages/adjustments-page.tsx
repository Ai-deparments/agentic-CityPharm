// /payroll/adjustments — "Jarima, bonus, avans": events (fines, bonuses, corrections), the catalog of types, and
// advances and debts. The tab lives in the URL (?tab=catalog|advances).
import { useSearchParams } from "react-router";
import { Card } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Page, PageHeader } from "@/components/shared/page";
import { useT } from "@/i18n";
import { AdjustmentsTab } from "../components/v2/adjustments-tab";
import { AdvancesTab } from "../components/v2/advances-tab";
import { CatalogTab } from "../components/v2/catalog-tab";

type Tab = "events" | "catalog" | "advances";
const TABS: Tab[] = ["events", "catalog", "advances"];
const isTab = (value: string | null): value is Tab => TABS.includes(value as Tab);

export function AdjustmentsPage() {
  const t = useT();
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab");
  const tab: Tab = isTab(raw) ? raw : "events";

  return (
    <Page>
      <Card className="flex flex-col gap-6">
        <PageHeader title={t("payrollV2.adjustments.title")} subtitle={t("payrollV2.adjustments.subtitle")} />
        <Tabs<Tab> value={tab} onValueChange={(next) => setParams(next === "events" ? {} : { tab: next }, { replace: true })}>
          <TabsList aria-label={t("payrollV2.adjustments.tabsAria")}>
            <TabsTrigger value="events">{t("payrollV2.adjustments.tab.events")}</TabsTrigger>
            <TabsTrigger value="catalog">{t("payrollV2.adjustments.tab.catalog")}</TabsTrigger>
            <TabsTrigger value="advances">{t("payrollV2.adjustments.tab.advances")}</TabsTrigger>
          </TabsList>
          <TabsContent value="events">
            <AdjustmentsTab />
          </TabsContent>
          <TabsContent value="catalog">
            <CatalogTab />
          </TabsContent>
          <TabsContent value="advances">
            <AdvancesTab />
          </TabsContent>
        </Tabs>
      </Card>
    </Page>
  );
}
