/* The procurement (Taʼminot) pages inside the monitor (#taminot, #taminot-order, #taminot-abc, #taminot-dead,
   #taminot-suppliers): the procurement engine's numbers (taminot/, read by services/taminot.py), already counted and
   formatted there; this side only lays them out. The engine speaks uz and ru: the page asks in uz, else in ru.
   Every number, row and day column opens what lies under it (Drill.tsx): a product, a supplier, a branch, a day. */
import { useMemo, useState, type ReactNode } from "react";
import { LoadingPanel } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import { useSales } from "../marketing/logic";
import { CellLink, openDrill, type Target } from "./Drill";
import { tmTexts, type TmTexts } from "./texts";

interface M { raw: number | null; fmt: string }
export type Row = Record<string, unknown>;
interface Fresh { stock_date?: string; stores?: number; suppliers?: number; manba?: { demo?: boolean; text?: string } }
export interface Page { meta?: { demo?: boolean; generated_at?: string }; freshness?: Fresh; [part: string]: unknown }

export const fmt = (v: unknown): string => {
  if (v && typeof v === "object" && "fmt" in (v as M)) return (v as M).fmt;
  if (v === null || v === undefined || v === "") return "—";
  return String(v);
};
export const raw = (v: unknown): number => (v && typeof v === "object" && "raw" in (v as M) ? Number((v as M).raw) || 0 : Number(v) || 0);
export const rows = (part: unknown, key = "rows"): Row[] => {
  const found = part && typeof part === "object" ? (part as Record<string, unknown>)[key] : null;
  return Array.isArray(found) ? (found as Row[]) : [];
};

export function useTm(view: string, what: string, active: boolean, visit: number, extra: Record<string, string> = {}) {
  const { lang } = useMonitor();
  const t = tmTexts[lang === "uz" ? "uz" : "ru"];
  const q = new URLSearchParams({ lang: lang === "uz" ? "uz" : "ru", ...extra }).toString();
  const { data, failed, error, retry } = useSales<Page>(view, `/api/taminot/${what}`, q, active, visit, { quiet: true });
  return { t, data, failed, error, retry };
}

/* ------------------------------------------------------------------ shared parts */
/** The engine's summary: its first line in bold (**…**) is the lead, the rest plain lines. */
function Lead({ text, max = 4 }: { text?: unknown; max?: number }) {
  if (typeof text !== "string" || !text.trim()) return null;
  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
  const [first, ...rest] = lines;
  return (
    <div className="tm-lead">
      <p className="tm-lead-main">{first.replace(/\*\*/g, "")}</p>
      {rest.slice(0, max).map((l, i) => <p key={i}>{l.replace(/\*\*/g, "")}</p>)}
    </div>
  );
}

function Source({ data, t }: { data: Page; t: TmTexts }) {
  const f = data.freshness ?? {};
  const demo = data.meta?.demo || f.manba?.demo;
  return (
    <div className="tm-source">
      {demo && <span className="tm-badge demo">{t.demo}</span>}
      <span>{t.asOf} {f.stock_date ?? "—"}</span>
      {f.stores ? <span>· {t.branches}: {f.stores}</span> : null}
      {f.suppliers ? <span>· {t.suppliersN}: {f.suppliers}</span> : null}
      {demo && <span className="tm-ask">{t.demoNote}</span>}
    </div>
  );
}

export function Kpi({ label, value, sub, tone, open }: { label: string; value: string; sub?: string; tone?: "bad" | "good"; open?: Target }) {
  const cls = tone ? `tm-kpi ${tone}` : "tm-kpi";
  const inner = (
    <>
      <span className="tm-kpi-label">{label}</span>
      <span className="tm-kpi-value">{value}</span>
      {sub && <span className="tm-kpi-sub">{sub}</span>}
    </>
  );
  return open
    ? <button type="button" className={cls} onClick={() => openDrill(open)}>{inner}</button>
    : <div className={cls}>{inner}</div>;
}

/** "What to do today": each line opens the rows behind it (a plan kind → the number it is about). */
const PLAN_OPEN: Record<string, string> = { order: "ending", price: "price", dead: "dead", debt: "debt", owed: "owed", check: "debt" };
export function Plan({ rows: plan }: { rows: Row[] }) {
  return (
    <ol className="tm-plan">
      {plan.map((r, i) => {
        const to = PLAN_OPEN[String(r.kind)];
        const inner = (
          <>
            <i aria-hidden="true" />
            <b>{String(r.title)}</b>
            <span>{String(r.detail ?? "")}</span>
            {r.sum ? <em>{fmt(r.sum)}</em> : null}
          </>
        );
        return (
          <li key={i} className={`u-${String(r.urgency ?? "low")}`}>
            {to ? <button type="button" onClick={() => openDrill({ kind: "kpi", key: to })}>{inner}</button> : <div>{inner}</div>}
          </li>
        );
      })}
    </ol>
  );
}

export function Card({ title, note, children, id }: { title: string; note?: string; children: ReactNode; id?: string }) {
  return (
    <section className="tm-card" id={id}>
      <header><h2>{title}</h2>{note && <span className="tm-card-note">{note}</span>}</header>
      {children}
    </section>
  );
}

export interface Col { key: string; label: string; num?: boolean; render?: (r: Row) => ReactNode }

/** A column whose cell opens its own sheet (a supplier in a product's row). */
export const linkCol = (c: Col, kind: Target["kind"]): Col => ({
  ...c, render: (r) => (r[c.key] ? <CellLink to={{ kind, key: String(r[c.key]) }}>{String(r[c.key])}</CellLink> : "—"),
});
/** Each row opens the product by its name. */
export const byName = (r: Row): Target | null => (r.name ? { kind: "item", key: String(r.name) } : null);

export function Table({ cols, data, limit = 50, empty, open, inside }: {
  cols: Col[]; data: Row[]; limit?: number; empty: string; open?: (r: Row) => Target | null; inside?: boolean;
}) {
  const [all, setAll] = useState(false);
  const { lang } = useMonitor();
  const t = tmTexts[lang === "uz" ? "uz" : "ru"];
  if (!data.length) return <p className="tm-empty">{empty}</p>;
  const shown = all ? data : data.slice(0, limit);
  return (
    <div className="tm-table-wrap">
      <table className="tm-table">
        <thead><tr>{cols.map((c) => <th key={c.key} className={c.num ? "num" : undefined}>{c.label}</th>)}{open && <th className="go" aria-hidden="true" />}</tr></thead>
        <tbody>
          {shown.map((r, i) => {
            const to = open ? open(r) : null;
            const go = to ? () => openDrill(to, inside) : undefined;
            return (
              <tr key={i} className={to ? "open" : undefined} tabIndex={to ? 0 : undefined} onClick={go}
                  onKeyDown={go ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } } : undefined}>
                {cols.map((c) => <td key={c.key} className={c.num ? "num" : undefined}>{c.render ? c.render(r) : fmt(r[c.key])}</td>)}
                {open && <td className="go" aria-hidden="true">{to ? "›" : ""}</td>}
              </tr>
            );
          })}
        </tbody>
      </table>
      {data.length > limit && (
        <button type="button" className="tm-more" onClick={() => setAll(!all)}>
          {all ? t.less : `${t.more} (${data.length})`}
        </button>
      )}
    </div>
  );
}

/** Columns: one bar a day (or a point), the last `days`; the axis says the first, middle and last day. */
export function DayBars({ points, days = 60, label, onPick }: { points: Row[]; days?: number; label: string; onPick?: (p: Row) => void }) {
  const shown = points.slice(-days);
  if (!shown.length) return null;
  const top = Math.max(...shown.map((p) => raw(p.revenue)), 1);
  const w = 1000, h = 220, gap = 2, bw = w / shown.length - gap;
  return (
    <figure className="tm-chart" aria-label={label}>
      <svg viewBox={`0 0 ${w} ${h}`} role="img" preserveAspectRatio="none">
        {[0.25, 0.5, 0.75, 1].map((g) => <line key={g} x1="0" x2={w} y1={h - h * g} y2={h - h * g} className="grid" />)}
        {shown.map((p, i) => {
          const v = raw(p.revenue), bh = Math.max(2, (v / top) * (h - 8));
          const pick = p.iso ? () => (onPick ? onPick(p) : openDrill({ kind: "day", key: String(p.iso) })) : undefined;
          return (
            <rect key={i} x={i * (bw + gap)} y={h - bh} width={bw} height={bh} rx="3" className={pick ? "tm-bar open" : "tm-bar"}
                  role={pick ? "button" : undefined} tabIndex={pick ? 0 : undefined} aria-label={`${p.date}: ${fmt(p.revenue)}`} onClick={pick}
                  onKeyDown={pick ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } } : undefined}>
              <title>{`${p.date}: ${fmt(p.revenue)}`}</title>
            </rect>
          );
        })}
      </svg>
      <div className="tm-axis"><span>{String(shown[0].date)}</span><span>{String(shown[Math.floor(shown.length / 2)].date)}</span><span>{String(shown[shown.length - 1].date)}</span></div>
      <figcaption>{label} · {String(shown[shown.length - 1].date)}: {fmt(shown[shown.length - 1].revenue)}</figcaption>
    </figure>
  );
}

/** A share bar: each part's width by its value, its label under it. */
function Shares({ parts }: { parts: { label: string; value: number; text: string; tone: string }[] }) {
  const total = parts.reduce((s, p) => s + Math.max(0, p.value), 0) || 1;
  return (
    <div className="tm-shares">
      <div className="tm-shares-bar">
        {parts.map((p) => <span key={p.label} className={`tone-${p.tone}`} style={{ width: `${(Math.max(0, p.value) / total) * 100}%` }} />)}
      </div>
      <ul>{parts.map((p) => <li key={p.label}><i className={`tone-${p.tone}`} />{p.label}<b>{p.text}</b></li>)}</ul>
    </div>
  );
}

export function Frame({ id, d, children }: { id: string; d: ReturnType<typeof useTm>; children: (data: Page) => ReactNode }) {
  if (d.failed && !d.data) {
    return (
      <div className="tm-page" id={id}>
        <div className="tm-card tm-error"><p>{d.t.failed}</p><p className="tm-empty">{d.error}</p>
          <button type="button" className="btn" onClick={d.retry}>{d.t.retry}</button></div>
      </div>
    );
  }
  if (!d.data) return <div className="tm-page" id={id}><LoadingPanel /></div>;
  return <div className="tm-page" id={id}><Source data={d.data} t={d.t} />{children(d.data)}</div>;
}

/* ------------------------------------------------------------------ #taminot: today */
export function TaminotHome({ active, visit }: ViewProps) {
  const d = useTm("taminot", "home", active, visit);
  const { t } = d;
  return (
    <Frame id="taminot-page" d={d}>{(data) => {
      const bugun = (data.bugun ?? {}) as Record<string, Record<string, unknown>>;
      const now = bugun.now ?? {}, soon = bugun.soon ?? {};
      const kpi = (Array.isArray(data.kpi) ? data.kpi : []) as Row[];
      return (
        <>
          <div className="tm-kpis">
            <Kpi label={t.runOut} value={String(now.count ?? 0)} sub={`${t.orderFor} ${fmt(now.total)}`} tone="bad" open={{ kind: "kpi", key: "runout" }} />
            <Kpi label={t.lost} value={fmt(now.lost)} sub={t.lostSub} tone="bad" open={{ kind: "kpi", key: "lost" }} />
            <Kpi label={t.soon} value={String(soon.count ?? 0)} sub={t.soonSub} open={{ kind: "kpi", key: "soon" }} />
            {kpi.slice(0, 3).map((k) => <Kpi key={String(k.id)} label={String(k.label)} value={fmt(k.v)} sub={String(k.hint ?? "")} open={{ kind: "kpi", key: String(k.id) }} />)}
          </div>
          <div className="tm-grid2">
            <Card title={t.plan} id="tm-plan"><Plan rows={rows(data.plan)} /></Card>
            <Card title={t.orderToday} note={`${now.count ?? 0} · ${fmt(now.total)}`} id="tm-now">
              <Table empty={t.none} limit={8} data={rows(now)} open={byName} cols={[
                { key: "name", label: t.product },
                { key: "days_left", label: t.daysLeft, num: true },
                { key: "qty", label: t.qty, num: true },
                { key: "cost", label: t.sum, num: true },
              ]} />
            </Card>
          </div>
          <Card title={t.salesByDay} id="tm-sales">
            <DayBars points={(Array.isArray(data.sales_daily) ? data.sales_daily : []) as Row[]} label={t.revenue} />
          </Card>
          <Card title={t.branchesTitle} id="tm-branches">
            <Table empty={t.none} data={rows(data.filialy)} open={(r) => ({ kind: "branch", key: String(r.id) })} cols={[
              { key: "name", label: t.branch },
              { key: "ostatok_sum", label: t.stockSum, num: true },
              { key: "vyruchka", label: t.revenue30, num: true },
              { key: "pribyl", label: t.profit30, num: true },
              { key: "tugagan", label: t.outOfStock, num: true },
              { key: "mertvo_sum", label: t.idleSum, num: true },
            ]} />
          </Card>
        </>
      );
    }}</Frame>
  );
}

/* ------------------------------------------------------------------ #taminot-order */
export function TaminotOrder({ active, visit }: ViewProps) {
  const [budget, setBudget] = useState("");
  const [asked, setAsked] = useState("");
  const d = useTm("taminot-order", "order", active, visit, asked ? { budget: asked } : {});
  const { t } = d;
  return (
    <Frame id="taminot-order-page" d={d}>{(data) => {
      const order = (data.order ?? {}) as Record<string, unknown>;
      const soon = ((data.bugun ?? {}) as Record<string, unknown>).soon;
      return (
        <>
          <Card title={t.orderTitle} id="tm-order">
            <Lead text={order.text} max={2} />
            <form className="tm-budget" onSubmit={(e) => { e.preventDefault(); setAsked(budget.replace(/\D/g, "")); }}>
              <label htmlFor="tm-budget">{t.budget}</label>
              <input id="tm-budget" inputMode="numeric" value={budget} placeholder="50 000 000" onChange={(e) => setBudget(e.target.value)} />
              <button type="submit" className="btn primary">{t.fit}</button>
              {asked && <button type="button" className="btn" onClick={() => { setAsked(""); setBudget(""); }}>{t.clear}</button>}
            </form>
            <p className="tm-rule">{t.rule(String(order.lead_days ?? "—"), String(order.safety_days ?? "—"), String(order.cover_after_days ?? "—"))}</p>
            <Table empty={t.none} data={rows(order)} open={byName} cols={[
              { key: "name", label: t.product },
              { key: "stock", label: t.stock, num: true },
              { key: "daily", label: t.daily, num: true },
              { key: "days_left", label: t.daysLeft, num: true },
              { key: "order_qty", label: t.orderQty, num: true },
              { key: "price", label: t.price, num: true },
              { key: "cost_total", label: t.sum, num: true },
              { key: "lost_profit", label: t.lostIfNot, num: true },
            ]} />
          </Card>
          <Card title={t.soonTitle} id="tm-soon">
            <Table empty={t.none} limit={15} data={rows(soon)} open={byName} cols={[
              { key: "name", label: t.product },
              { key: "days_left", label: t.daysLeft, num: true },
              { key: "order_by", label: t.orderBy },
            ]} />
          </Card>
        </>
      );
    }}</Frame>
  );
}

/* ------------------------------------------------------------------ #taminot-abc */
export function TaminotAbc({ active, visit }: ViewProps) {
  const d = useTm("taminot-abc", "abc", active, visit);
  const [cls, setCls] = useState("");
  const { t } = d;
  const all = rows(d.data?.abc);
  const shown = useMemo(() => (cls ? all.filter((r) => r.cls === cls) : all), [all, cls]);
  return (
    <Frame id="taminot-abc-page" d={d}>{(data) => {
      const abc = (data.abc ?? {}) as Record<string, Record<string, unknown>>;
      const counts = abc.counts ?? {}, money = abc.profit_by_class ?? {};
      return (
        <>
          <Card title={t.abcTitle} id="tm-abc">
            <Lead text={abc.text as unknown} max={3} />
            <Shares parts={["A", "B", "C"].map((c, i) => ({
              label: `${c}: ${counts[c] ?? 0} ${t.items}`, value: raw(money[c]), text: fmt(money[c]), tone: ["a", "b", "c"][i],
            }))} />
          </Card>
          <Card title={t.abcList} id="tm-abc-list">
            <div className="tm-filter" role="group">
              {["", "A", "B", "C"].map((c) => (
                <button key={c || "all"} type="button" className={cls === c ? "on" : undefined} aria-pressed={cls === c} onClick={() => setCls(c)}>
                  {c || t.all}
                </button>
              ))}
            </div>
            <Table empty={t.none} data={shown} open={byName} cols={[
              { key: "cls", label: t.cls, render: (r) => <span className={`tm-cls c-${String(r.cls).toLowerCase()}`}>{String(r.cls)}</span> },
              { key: "name", label: t.product },
              { key: "qty", label: t.sold30, num: true },
              { key: "profit", label: t.profit30, num: true },
            ]} />
          </Card>
        </>
      );
    }}</Frame>
  );
}

/* ------------------------------------------------------------------ #taminot-dead */
export function TaminotDead({ active, visit }: ViewProps) {
  const d = useTm("taminot-dead", "dead", active, visit);
  const { t } = d;
  return (
    <Frame id="taminot-dead-page" d={d}>{(data) => {
      const dead = (data.dead ?? {}) as Record<string, unknown>;
      const cats = (Array.isArray(dead.by_cat) ? dead.by_cat : []) as Row[];
      return (
        <>
          <div className="tm-kpis">
            <Kpi label={t.idleMoney} value={fmt(dead.total)} tone="bad" open={{ kind: "kpi", key: "dead" }} />
            <Kpi label={t.idleItems} value={String(dead.total_rows ?? 0)} open={{ kind: "kpi", key: "dead" }} />
          </div>
          <Card title={t.deadTitle} id="tm-dead">
            <Lead text={dead.text} max={1} />
            <Shares parts={cats.map((c, i) => ({ label: `${c.name} (${c.n})`, value: raw(c.money), text: fmt(c.money), tone: ["a", "b", "c", "d"][i % 4] }))} />
          </Card>
          <Card title={t.deadList} id="tm-dead-list">
            <Table empty={t.none} data={rows(dead)} open={byName} cols={[
              { key: "name", label: t.product },
              { key: "cat", label: t.category },
              linkCol({ key: "supplier", label: t.supplier }, "supplier"),
              { key: "qty", label: t.qty, num: true },
              { key: "money", label: t.sum, num: true },
              { key: "arrived", label: t.arrived },
              { key: "days", label: t.days, num: true },
            ]} />
          </Card>
        </>
      );
    }}</Frame>
  );
}

/* ------------------------------------------------------------------ #taminot-suppliers */
export function TaminotSuppliers({ active, visit }: ViewProps) {
  const d = useTm("taminot-suppliers", "suppliers", active, visit);
  const { t } = d;
  return (
    <Frame id="taminot-suppliers-page" d={d}>{(data) => {
      const dolgi = (data.dolgi ?? {}) as Record<string, unknown>;
      const tolov = (data.tolov ?? {}) as Record<string, unknown>;
      const groups = (Array.isArray(tolov.groups) ? tolov.groups : []) as Row[];
      const qimmat = (data.qimmat ?? {}) as Record<string, unknown>;
      return (
        <>
          <div className="tm-kpis">
            <Kpi label={t.weOwe} value={fmt(dolgi.unpaid_total)} sub={`${dolgi.we_n ?? 0} ${t.suppliersN.toLowerCase()}`} tone="bad" open={{ kind: "kpi", key: "debt" }} />
            <Kpi label={t.theyOwe} value={fmt(dolgi.owed_total)} sub={`${dolgi.owed_n ?? 0} ${t.suppliersN.toLowerCase()}`} tone="good" open={{ kind: "kpi", key: "owed" }} />
            {groups.slice(0, 2).map((g) => <Kpi key={String(g.key)} label={String(g.title)} value={fmt(g.sum)} sub={`${rows(g).length} ${t.docs}`} open={{ kind: "kpi", key: `pay-${String(g.key)}` }} />)}
          </div>
          <Card title={t.suppliersTitle} id="tm-suppliers">
            <Table empty={t.none} data={rows(data.postavshiki)} open={(r) => ({ kind: "supplier", key: String(r.name) })} cols={[
              { key: "name", label: t.supplier },
              { key: "bought", label: t.bought, num: true },
              { key: "share", label: t.share, num: true },
              { key: "deliveries", label: t.deliveries, num: true },
              { key: "last_date", label: t.lastDelivery },
              { key: "unpaid", label: t.weOwe, num: true },
            ]} />
          </Card>
          {groups.map((g) => (
            <Card key={String(g.key)} title={`${t.pay}: ${String(g.title)}`} note={fmt(g.sum)} id={`tm-pay-${String(g.key)}`}>
              <Table empty={t.none} limit={10} data={rows(g)} open={(r) => ({ kind: "supplier", key: String(r.supplier) })} cols={[
                { key: "date", label: t.date },
                { key: "supplier", label: t.supplier },
                { key: "doc", label: t.doc },
                { key: "sum", label: t.sum, num: true },
              ]} />
            </Card>
          ))}
          <Card title={t.dearer} id="tm-dearer">
            <Lead text={qimmat.text} max={0} />
            <Table empty={t.none} limit={15} data={rows(qimmat)} open={byName} cols={[
              { key: "name", label: t.product },
              linkCol({ key: "supplier", label: t.supplier }, "supplier"),
              { key: "prev", label: t.prevPrice, num: true },
              { key: "last", label: t.lastPrice, num: true },
              { key: "pct", label: "%", num: true },
              { key: "extra", label: t.overpaid, num: true },
            ]} />
          </Card>
        </>
      );
    }}</Frame>
  );
}
