/* The Kamera pages inside the monitor (#kamera, #kamera-events): each branch's cameras, online or offline, and the
   events the video system reports (cash desk ↔ video, queues, broken standards), counted by services/kamera.py
   (demo until City Pharm names its video system). Every number, row and day column opens what lies under it, in the
   same glass sheet as the procurement pages (taminot/Drill.tsx). */
import { useState } from "react";
import { useMonitor, type ViewProps } from "../context";
import { useSales } from "../marketing/logic";
import { Card, DayBars, Frame, Kpi, Table, fmt, rows, type Page, type Row } from "../taminot/TaminotViews";
import { openDrill, targetOf } from "../taminot/Drill";
import { tmTexts } from "../taminot/texts";

const said = {
  uz: {
    branches: "Filiallar", cameras: "Kameralar", online: "Ishlayapti", offline: "Oʻchiq", events: "Hodisalar", events7: "Hodisalar, 7 kun",
    kassa: "Kassa ↔ video", kassaSum: "Summa", last: "Soʻnggi hodisalar", offlineList: "Oʻchiq kameralar", byDay: "Kunlar boʻyicha hodisalar",
    byKind: "Hodisa turlari (7 kun)", when: "Vaqt", kind: "Turi", what: "Nima boʻldi", camera: "Kamera", branch: "Filial", sum: "Summa",
    status: "Holat", lastSeen: "Oxirgi aloqa", uptime: "Ishlagan, %", all: "Hammasi", none: "Hodisa yoʻq", allOk: "Hamma kamera ishlayapti",
  },
  ru: {
    branches: "Филиалы", cameras: "Камер", online: "Работают", offline: "Не в сети", events: "События", events7: "События за 7 дней",
    kassa: "Касса ↔ видео", kassaSum: "Сумма", last: "Последние события", offlineList: "Камеры не в сети", byDay: "События по дням",
    byKind: "Типы событий (7 дней)", when: "Время", kind: "Тип", what: "Что случилось", camera: "Камера", branch: "Филиал", sum: "Сумма",
    status: "Статус", lastSeen: "Последний сигнал", uptime: "Работала, %", all: "Все", none: "Событий нет", allOk: "Все камеры в сети",
  },
} as const;

function useKam(view: string, what: string, active: boolean, visit: number, extra: Record<string, string> = {}) {
  const { lang } = useMonitor();
  const l = lang === "uz" ? "uz" : "ru";
  const q = new URLSearchParams({ lang: l, ...extra }).toString();
  const { data, failed, error, retry } = useSales<Page>(view, `/api/kamera/${what}`, q, active, visit, { quiet: true });
  return { t: tmTexts[l], k: said[l], data, failed, error, retry };
}

const opens = (r: Row) => targetOf(r);

export function KameraHome({ active, visit }: ViewProps) {
  const d = useKam("kamera", "overview", active, visit);
  const { k } = d;
  return (
    <Frame id="kamera-page" d={d}>{(data) => {
      const kpi = (Array.isArray(data.kpi) ? data.kpi : []) as Row[];
      const kinds = (Array.isArray(data.by_kind) ? data.by_kind : []) as Row[];
      const offline = rows(data, "offline");
      return (
        <>
          <div className="tm-kpis">
            {kpi.map((x) => (
              <Kpi key={String(x.id)} label={String(x.label)} value={fmt(x.v)} sub={x.hint ? `${k.kassaSum}: ${String(x.hint)}` : undefined}
                   tone={x.tone === "bad" && (x.v as { raw?: number })?.raw ? "bad" : x.tone === "good" ? "good" : undefined}
                   open={{ kind: "camk", key: String(x.id) }} />
            ))}
          </div>
          <div className="tm-grid2">
            <Card title={k.byKind} id="kam-kinds">
              <ol className="tm-plan">
                {kinds.map((x) => (
                  <li key={String(x.id)} className={x.id === "kassa" ? "u-high" : x.id === "navbat" ? "u-mid" : "u-low"}>
                    <button type="button" onClick={() => openDrill({ kind: "camk", key: String(x.id) })}>
                      <i aria-hidden="true" /><b>{String(x.label)}</b><span>{k.events7}</span><em>{String(x.n)}</em>
                    </button>
                  </li>
                ))}
              </ol>
            </Card>
            <Card title={k.byDay} id="kam-days">
              <DayBars points={rows(data, "by_day")} days={7} label={k.events}
                       onPick={(p) => openDrill({ kind: "camk", key: `day-${String(p.iso)}` })} />
            </Card>
          </div>
          <Card title={k.branches} id="kam-branches">
            <Table empty={k.none} data={rows(data, "branches")} open={opens} cols={[
              { key: "name", label: k.branch },
              { key: "cameras", label: k.cameras, num: true },
              { key: "online", label: k.online, num: true },
              { key: "offline", label: k.offline, num: true },
              { key: "events", label: k.events7, num: true },
              { key: "kassa", label: k.kassa, num: true },
              { key: "kassa_sum", label: k.kassaSum, num: true },
            ]} />
          </Card>
          <div className="tm-grid2">
            <Card title={k.offlineList} note={String(offline.length)} id="kam-offline">
              <Table empty={k.allOk} data={offline} open={opens} cols={[
                { key: "branch", label: k.branch },
                { key: "name", label: k.camera },
                { key: "last_seen", label: k.lastSeen },
              ]} />
            </Card>
            <Card title={k.last} id="kam-last">
              <Table empty={k.none} limit={8} data={rows(data, "events")} open={opens} cols={[
                { key: "when", label: k.when },
                { key: "branch", label: k.branch },
                { key: "what", label: k.what },
              ]} />
            </Card>
          </div>
        </>
      );
    }}</Frame>
  );
}

export function KameraEvents({ active, visit }: ViewProps) {
  const [kind, setKind] = useState("");
  const d = useKam("kamera-events", "events", active, visit, kind ? { kind } : {});
  const { k } = d;
  return (
    <Frame id="kamera-events-page" d={d}>{(data) => {
      const kinds = (Array.isArray(data.kinds) ? data.kinds : []) as Row[];
      return (
        <Card title={k.events7} note={String(data.total ?? "")} id="kam-events">
          <div className="tm-filter" role="group">
            {[{ id: "", label: k.all, n: null }, ...kinds].map((x) => (
              <button key={String(x.id) || "all"} type="button" className={kind === x.id ? "on" : undefined} aria-pressed={kind === x.id}
                      onClick={() => setKind(String(x.id))}>
                {String(x.label)}{x.n !== null && x.n !== undefined ? ` · ${String(x.n)}` : ""}
              </button>
            ))}
          </div>
          <Table empty={k.none} data={rows(data)} open={opens} cols={[
            { key: "when", label: k.when },
            { key: "kind", label: k.kind },
            { key: "branch", label: k.branch },
            { key: "camera", label: k.camera },
            { key: "what", label: k.what },
            { key: "sum", label: k.sum, num: true },
          ]} />
        </Card>
      );
    }}</Frame>
  );
}

/** The cameras on the home page (#bosh): the same numbers as #kamera, each opening its rows. */
export function KameraStrip({ active, visit }: ViewProps) {
  const d = useKam("bosh-kamera", "overview", active, visit);
  const kpi = (Array.isArray(d.data?.kpi) ? d.data!.kpi : []) as Row[];
  if (!kpi.length) return null;
  return (
    <div className="tm-kpis bosh-kpis" id="bosh-kamera">
      {kpi.map((x) => (
        <Kpi key={String(x.id)} label={String(x.label)} value={fmt(x.v)}
             tone={x.tone === "bad" && (x.v as { raw?: number })?.raw ? "bad" : x.tone === "good" ? "good" : undefined}
             open={{ kind: "camk", key: String(x.id) }} />
      ))}
    </div>
  );
}
