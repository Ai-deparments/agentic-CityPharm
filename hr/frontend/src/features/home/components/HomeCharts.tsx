// «Tahlil» on Home (owner 26.11): the sections' charts under the desk, each card linking to its section. Staff and
// payroll are already on the desk above (PeopleCard, MoneyCard), so here: attendance, hiring and lessons. A card the
// person may not see (no attendance, hiring or lessons right) hides itself; the grid closes up around it.
import { useT } from "@/i18n";
import { DarslarCard, DavomatCard, YollashCard } from "@/features/grafik/cards";

export function HomeCharts() {
  const t = useT();
  return (
    <section aria-labelledby="home-charts" className="flex flex-col gap-4">
      <div>
        <h2 id="home-charts" className="text-lg font-semibold text-ink">{t("grafik.section.title")}</h2>
        <p className="mt-1 text-sm text-ink-3">{t("grafik.section.subtitle")}</p>
      </div>
      <div className="grid grid-cols-1 gap-6 2xl:grid-cols-2">
        <DavomatCard />
        <YollashCard />
      </div>
      <DarslarCard />
    </section>
  );
}
