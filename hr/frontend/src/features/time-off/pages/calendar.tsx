// «Kalendar» (03.12): who is away on which days, everyone HR can see; a list view is one click away.
import { Page } from "@/components/shared";
import { useT } from "@/i18n";
import { RequestsCard } from "../components/requests-card";

export function CalendarPage() {
  const t = useT();
  return (
    <Page>
      <RequestsCard title={t("time-off.page.calendar")} csvName="time-off-calendar.csv" scope="all" withCalendar defaultView="calendar" />
    </Page>
  );
}
