// Setting Time Off (frames 40–44): title on the background, sub-nav card (Holiday / Types & Policies) + content card.
import { CalendarDays, FileText } from "lucide-react";
import { useNavigate, useParams } from "react-router";
import { Page, PageHeader, SectionNav, SplitLayout } from "@/components/shared";
import { useT } from "@/i18n";
import { HolidaysSection } from "../components/holidays-section";
import { TypesSection } from "../components/types-section";

type Section = "holiday" | "types";

export function TimeOffSettingsPage() {
  const t = useT();
  const navigate = useNavigate();
  const params = useParams<{ section?: string }>();
  const section: Section = params.section === "types" ? "types" : "holiday";

  const sections = [
    { value: "holiday", label: t("time-off.settings.holiday"), icon: <CalendarDays /> },
    { value: "types", label: t("time-off.settings.types"), icon: <FileText /> },
  ] as const satisfies readonly { value: Section; label: string; icon: React.ReactNode }[];

  return (
    <Page>
      <PageHeader title={t("time-off.settings.title")} subtitle={t("time-off.settings.subtitle")} />
      <SplitLayout aside={<SectionNav aria-label={t("time-off.settings.nav")} items={sections} value={section} onValueChange={(next) => navigate(`/time-off/settings/${next}`)} />}>
        {section === "holiday" ? <HolidaysSection /> : <TypesSection />}
      </SplitLayout>
    </Page>
  );
}
