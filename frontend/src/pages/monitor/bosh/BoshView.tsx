/* City Pharm's home page (#bosh, the first page for business.view): the day in a few big numbers from the procurement
   engine (GET /api/taminot/summary), what to do today, sales by day, and every section of the platform as a large
   button — City Pharm's three departments (procurement, HR, cameras) in one place, one sign-in. Every number, line and day column opens what lies under it
   (taminot/Drill.tsx). */
import { Icon, type IconName } from "../../../components/Icon";
import { useMonitor, type ViewProps } from "../context";
import { HR_SECTIONS } from "../hr/HrView";
import { KameraStrip } from "../kamera/KameraViews";
import { Card, DayBars, Frame, Kpi, Plan, fmt, rows, useTm, type Row } from "../taminot/TaminotViews";

const said = {
  uz: {
    hello: "Xush kelibsiz", sections: "Boʻlimlar", procurement: "Taʼminot", hr: "Xodimlar va HR",
    weOwe: "Yetkazib beruvchilarga qarz", plan: "Bugun nima qilish kerak", sales: "Kunlik savdo (60 kun)", revenue: "Tushum",
    open: "Ochish", kamera: "Kamera",
    kam: [["kamera", "camera", "Filiallar kameralari"], ["kamera-events", "flag", "Hodisalar"]],
    tm: [["taminot", "alert", "Bugun"], ["taminot-order", "table", "Nima buyurtma qilish"], ["taminot-abc", "insights", "ABC"],
      ["taminot-dead", "clock", "Harakatsiz tovar"], ["taminot-suppliers", "route", "Yetkazib beruvchilar"]],
  },
  ru: {
    hello: "Добро пожаловать", sections: "Разделы", procurement: "Снабжение", hr: "Сотрудники и HR",
    weOwe: "Долг поставщикам", plan: "Что сделать сегодня", sales: "Продажи по дням (60 дней)", revenue: "Выручка",
    open: "Открыть", kamera: "Камеры",
    kam: [["kamera", "camera", "Камеры филиалов"], ["kamera-events", "flag", "События"]],
    tm: [["taminot", "alert", "Сегодня"], ["taminot-order", "table", "Что заказать"], ["taminot-abc", "insights", "ABC"],
      ["taminot-dead", "clock", "Товар без движения"], ["taminot-suppliers", "route", "Поставщики"]],
  },
} as const;

const HINTED = new Set(["ending", "lost", "stock_money", "dead"]);
const KPI_IDS = ["ending", "lost", "revenue30", "profit30", "stock_money", "dead"];

export function BoshView({ active, visit }: ViewProps) {
  const { lang, me } = useMonitor();
  const d = useTm("bosh", "summary", active, visit);
  const w = said[lang === "uz" ? "uz" : "ru"];
  return (
    <Frame id="bosh-page" d={d}>{(data) => {
      const kpi = (Array.isArray(data.kpi) ? data.kpi : []) as Row[];
      const byId = new Map(kpi.map((k) => [String(k.id), k]));
      const debts = (data.debts ?? {}) as Record<string, unknown>;
      return (
        <>
          <h2 className="bosh-hello">{w.hello}{me?.name ? `, ${me.name}` : ""}</h2>
          <div className="tm-kpis bosh-kpis">
            {KPI_IDS.map((id) => byId.get(id)).filter(Boolean).map((k) => (
              <Kpi key={String(k!.id)} label={String(k!.label)} value={fmt(k!.v)} sub={HINTED.has(String(k!.id)) ? String(k!.hint ?? "") : undefined}
                   tone={k!.id === "ending" || k!.id === "lost" || k!.id === "dead" ? "bad" : undefined} open={{ kind: "kpi", key: String(k!.id) }} />
            ))}
            <Kpi label={w.weOwe} value={fmt(debts.unpaid_total)} tone="bad" open={{ kind: "kpi", key: "debt" }} />
          </div>
          <div className="tm-grid2">
            <Card title={w.plan} id="bosh-plan"><Plan rows={rows(data.plan)} /></Card>
            <Card title={w.sales} id="bosh-sales">
              <DayBars points={(Array.isArray(data.sales_daily) ? data.sales_daily : []) as Row[]} label={w.revenue} />
            </Card>
          </div>
          <section className="bosh-sections bosh-kam" aria-label={w.kamera}>
            <h2>{w.kamera} <span className="tm-badge demo">Demo</span></h2>
            <KameraStrip active={active} visit={visit} />
          </section>
          <section className="bosh-sections" aria-label={w.sections}>
            <h2>{w.procurement}</h2>
            <div className="bosh-tiles">
              {w.tm.map(([view, icon, label]) => (
                <a key={view} href={`#${view}`} className="bosh-tile"><Icon name={icon as IconName} className="i lg" /><span>{label}</span></a>
              ))}
            </div>
            <h2>{w.hr}</h2>
            <div className="bosh-tiles">
              {HR_SECTIONS.slice(1, 8).map((s) => (
                <a key={s.to} href={`#hr?page=${encodeURIComponent(s.to)}`} className="bosh-tile">
                  <Icon name={s.icon} className="i lg" /><span>{s.label[lang === "uz" ? "uz" : "en"]}</span>
                </a>
              ))}
            </div>
            <h2>{w.kamera}</h2>
            <div className="bosh-tiles">
              {w.kam.map(([view, icon, label]) => (
                <a key={view} href={`#${view}`} className="bosh-tile"><Icon name={icon as IconName} className="i lg" /><span>{label}</span></a>
              ))}
            </div>
          </section>
        </>
      );
    }}</Frame>
  );
}
