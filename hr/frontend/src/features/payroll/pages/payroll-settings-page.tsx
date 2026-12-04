// Frames 56–57 — Setting Payroll: title on the background, vertical section nav card + form card.
import { useMemo } from "react";
import { useSearchParams } from "react-router";
import { Settings, Wallet } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader, SplitLayout } from "@/components/shared/page";
import { SectionNav } from "@/components/shared/section-nav";
import { t, useT } from "@/i18n";
import { usePayrollSettings } from "../api/queries";
import { CompensationSettingsForm } from "../components/compensation-settings-form";
import { GeneralSettingsForm } from "../components/general-settings-form";

// «Toʻlov davri» (PayCycle) is gone from here (03.12): its repeat, cut-off, person in charge and reminder were read by
// nothing — the pay month is the calendar month of the sheet (payroll/sheet.py). The server keeps the old rows.
type Section = "general" | "compensation";
const SECTIONS: Section[] = ["general", "compensation"];
const isSection = (value: string | null): value is Section => SECTIONS.includes(value as Section);

const NAV_ITEMS = [
  { value: "general" as const, label: t("payroll.settings.nav.general"), icon: <Settings /> },
  { value: "compensation" as const, label: t("payroll.settings.nav.compensation"), icon: <Wallet /> },
];

function FormSkeleton() {
  return (
    <div className="flex flex-col gap-7" aria-busy>
      <Skeleton className="h-5 w-32" />
      <div className="flex flex-col gap-3">
        <Skeleton className="h-3 w-24" />
        <Skeleton shape="block" className="h-[52px] w-full rounded-control" />
      </div>
      <div className="flex flex-col gap-3">
        <Skeleton className="h-3 w-56" />
        <div className="grid grid-cols-2 gap-6">
          <Skeleton shape="block" className="h-[52px] w-full rounded-control" />
          <Skeleton shape="block" className="h-[52px] w-full rounded-control" />
        </div>
      </div>
    </div>
  );
}

export function PayrollSettingsPage() {
  const t = useT();
  const [params, setParams] = useSearchParams();
  const section: Section = useMemo(() => (isSection(params.get("tab")) ? (params.get("tab") as Section) : "general"), [params]);
  const settings = usePayrollSettings();

  const setSection = (next: Section) => setParams(next === "general" ? {} : { tab: next }, { replace: true });

  return (
    <Page>
      <PageHeader title={t("payroll.settings.title")} subtitle={t("payroll.settings.subtitle")} />
      <SplitLayout aside={<SectionNav aria-label={t("payroll.settings.navAria")} items={NAV_ITEMS} value={section} onValueChange={setSection} />}>
        <Card>
            {settings.isPending ? (
              <FormSkeleton />
            ) : settings.isError ? (
              <EmptyState
                title={t("payroll.settings.loadErrorTitle")}
                description={t("payroll.settings.loadErrorDescription")}
                action={<Button onClick={() => settings.refetch()}>{t("common.action.tryAgain")}</Button>}
              />
            ) : section === "general" ? (
              <GeneralSettingsForm settings={settings.data} />
            ) : (
              <CompensationSettingsForm settings={settings.data} />
            )}
        </Card>
      </SplitLayout>
    </Page>
  );
}
