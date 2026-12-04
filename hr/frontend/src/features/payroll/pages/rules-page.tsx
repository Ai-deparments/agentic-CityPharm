// /payroll/rules — "Hisob qoidalari": sales percent and KPI, seniority, lateness, the sales import and the finance MCP
// door. Section nav on the left like the payroll settings page; the section lives in the URL (?tab=).
import { useSearchParams } from "react-router";
import { Clock, FileSpreadsheet, Medal, Plug, TrendingUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { EmptyState } from "@/components/shared/empty-state";
import { Page, PageHeader, SplitLayout } from "@/components/shared/page";
import { SectionNav } from "@/components/shared/section-nav";
import { useT } from "@/i18n";
import { usePayrollRules } from "../api/queries-v2";
import { FinanceMcpSection } from "../components/v2/finance-mcp";
import { LatenessForm, SalesKpiForm, SeniorityForm } from "../components/v2/rules-forms";
import { SalesImportSection } from "../components/v2/sales-import";

type Section = "sales" | "seniority" | "lateness" | "import" | "mcp";
const SECTIONS: Section[] = ["sales", "seniority", "lateness", "import", "mcp"];
const isSection = (value: string | null): value is Section => SECTIONS.includes(value as Section);

function FormSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy>
      <Skeleton className="h-5 w-48" />
      <Skeleton className="h-3 w-80" />
      <Skeleton shape="block" className="h-[52px] w-full rounded-control" />
      <Skeleton shape="block" className="h-[52px] w-full rounded-control" />
    </div>
  );
}

export function RulesPage() {
  const t = useT();
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab");
  const section: Section = isSection(raw) ? raw : "sales";
  const needsRules = section === "sales" || section === "seniority" || section === "lateness";
  const rules = usePayrollRules();

  const items = [
    { value: "sales" as const, label: t("payrollV2.rules.nav.sales"), icon: <TrendingUp /> },
    { value: "seniority" as const, label: t("payrollV2.rules.nav.seniority"), icon: <Medal /> },
    { value: "lateness" as const, label: t("payrollV2.rules.nav.lateness"), icon: <Clock /> },
    { value: "import" as const, label: t("payrollV2.rules.nav.import"), icon: <FileSpreadsheet /> },
    { value: "mcp" as const, label: t("payrollV2.rules.nav.mcp"), icon: <Plug /> },
  ];

  return (
    <Page>
      <PageHeader title={t("payrollV2.rules.title")} subtitle={t("payrollV2.rules.subtitle")} />
      <SplitLayout
        aside={<SectionNav aria-label={t("payrollV2.rules.navAria")} items={items} value={section} onValueChange={(next) => setParams(next === "sales" ? {} : { tab: next }, { replace: true })} />}
      >
        <Card>
          {needsRules ? (
            rules.isPending ? (
              <FormSkeleton />
            ) : rules.isError ? (
              <EmptyState title={t("payrollV2.state.loadError")} action={<Button onClick={() => rules.refetch()}>{t("payrollV2.action.retry")}</Button>} />
            ) : section === "sales" ? (
              <SalesKpiForm rules={rules.data} />
            ) : section === "seniority" ? (
              <SeniorityForm rules={rules.data} />
            ) : (
              <LatenessForm rules={rules.data} />
            )
          ) : section === "import" ? (
            <SalesImportSection />
          ) : (
            <FinanceMcpSection />
          )}
        </Card>
      </SplitLayout>
    </Page>
  );
}
