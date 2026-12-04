// Frames 50–52: "Davomat sozlamalari" with a left sub-nav (Umumiy / Joylashuv va siyosat / QR-kod) and a content card.
import { useMemo } from "react";
import { List, Globe, Settings } from "lucide-react";
import { useSearchParams } from "react-router";
import { Page, PageHeader, SectionNav, SplitLayout } from "@/components/shared";
import { useT } from "@/i18n";
import { GeneralSettingsSection } from "../components/settings-general";
import { LocationPolicySection } from "../components/settings-location";
import { QrCodeSection } from "../components/settings-qr";

type Section = "general" | "location" | "qr-code";
const SECTIONS: Section[] = ["general", "location", "qr-code"];

export function AttendanceSettingsPage() {
  const t = useT();
  const [params, setParams] = useSearchParams();
  const raw = params.get("section");
  const section: Section = SECTIONS.find((s) => s === raw) ?? "general";
  const items = useMemo(
    () => [
      { value: "general" as const, label: t("attendance.settings.section.general"), icon: <Settings /> },
      { value: "location" as const, label: t("attendance.settings.section.location"), icon: <Globe /> },
      { value: "qr-code" as const, label: t("attendance.settings.section.qr"), icon: <List /> },
    ],
    [t],
  );

  return (
    <Page>
      <PageHeader title={t("attendance.settings.title")} subtitle={t("attendance.settings.subtitle")} />
      <SplitLayout aside={<SectionNav aria-label={t("attendance.settings.nav")} items={items} value={section} onValueChange={(value) => setParams({ section: value })} />}>
        {section === "general" ? <GeneralSettingsSection /> : section === "location" ? <LocationPolicySection /> : <QrCodeSection />}
      </SplitLayout>
    </Page>
  );
}
