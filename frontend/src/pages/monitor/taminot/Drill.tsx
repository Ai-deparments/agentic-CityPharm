/* What lies under a number: a glass sheet from the right (DrillHost, mounted once by MonitorPage) that shows a product,
   a supplier, a branch, a day of sales or one big number taken apart, as the server counts them
   (GET /api/taminot/drill/<kind>?key=, services/taminot_drill.py), and the same for the cameras
   (GET /api/kamera/drill/<kind>?key=, services/kamera.py). Every row that leads further opens the next one
   inside the sheet; «Back» goes to the one before. A number on a page opens a fresh sheet; a new page closes it. */
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { getJson } from "../../../lib/api";
import { LoadingPanel } from "../bits";
import { useMonitor } from "../context";
import { DayBars, Table, fmt, type Row } from "./TaminotViews";

export interface Target { kind: "item" | "supplier" | "branch" | "day" | "kpi" | "camb" | "cam" | "camev" | "camk"; key: string }
/** The camera kinds are the Kamera pages' (services/kamera.py), the rest the procurement engine's. */
const apiOf = (kind: Target["kind"]) => (kind.startsWith("cam") ? "/api/kamera/drill/" : "/api/taminot/drill/");
interface Col { key: string; label: string; num?: boolean }
interface Block { type: "facts" | "table" | "bars"; title?: string; items?: Row[]; rows?: Row[]; cols?: Col[]; points?: Row[]; links?: Record<string, string> }
interface Answer { title: string; subtitle?: string; total?: { label: string; value: unknown }; blocks: Block[]; note?: string }

const said = {
  uz: { back: "Orqaga", close: "Yopish", failed: "Maʼlumotni olib boʻlmadi.", retry: "Qayta urinish", none: "Qator yoʻq", day: "Kun" },
  ru: { back: "Назад", close: "Закрыть", failed: "Не удалось получить данные.", retry: "Повторить", none: "Строк нет", day: "День" },
} as const;

/* ------------------------------------------------------------------ the stack of open sheets */
let stack: Target[] = [];
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());
const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; };

/** Open a sheet: from a page a fresh one, from inside a sheet the next on its stack. */
export function openDrill(target: Target, inside = false): void {
  stack = inside ? [...stack, target] : [target];
  emit();
}
export function backDrill(): void { stack = stack.slice(0, -1); emit(); }
export function closeDrill(): void { if (stack.length) { stack = []; emit(); } }

/** The target a row carries from the server (`_open`), if any. */
export const targetOf = (r: Row): Target | null => {
  const o = r._open as Target | undefined;
  return o && typeof o.kind === "string" && typeof o.key === "string" ? o : null;
};

/** A link inside a table cell: opens its own sheet without opening the row's. */
export function CellLink({ to, inside, children }: { to: Target; inside?: boolean; children: string }) {
  return (
    <button type="button" className="tm-link" onClick={(e) => { e.stopPropagation(); openDrill(to, inside); }}>{children}</button>
  );
}

export function DrillHost() {
  const st = useSyncExternalStore(subscribe, () => stack);
  const top = st[st.length - 1];
  const { lang } = useMonitor();
  const l = lang === "uz" ? "uz" : "ru";
  const w = said[l];
  const [got, setGot] = useState<{ id: string; body?: Answer; error?: string } | null>(null);
  const [tries, setTries] = useState(0);
  const close = useRef<HTMLButtonElement>(null);
  const id = top ? `${top.kind}|${top.key}|${l}` : "";

  useEffect(() => {
    if (!top) return;
    let live = true;
    getJson<Answer>(`${apiOf(top.kind)}${top.kind}?${new URLSearchParams({ key: top.key, lang: l })}`)
      .then((body) => { if (live) setGot({ id, body }); })
      .catch((e: Error) => { if (live) setGot({ id, error: e.message }); });
    return () => { live = false; };
  }, [id, tries]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!top) return;
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") closeDrill(); };
    window.addEventListener("keydown", key);
    window.addEventListener("hashchange", closeDrill);
    return () => { window.removeEventListener("keydown", key); window.removeEventListener("hashchange", closeDrill); };
  }, [!!top]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (top) close.current?.focus(); }, [!!top]);   // eslint-disable-line react-hooks/exhaustive-deps

  if (!top) return null;
  const body = got?.id === id ? got.body : undefined;
  const error = got?.id === id ? got.error : undefined;
  const title = body?.title ?? (top.kind === "kpi" ? "" : top.key);
  return createPortal(
    <>
      <div className="dr-scrim" onClick={closeDrill} />
      <aside className="dr-sheet" role="dialog" aria-modal="true" aria-label={title || w.day} id="drill">
        <header className="dr-head">
          {st.length > 1 && <button type="button" className="btn small" onClick={backDrill}>← {w.back}</button>}
          <h2>{body?.subtitle && <small>{body.subtitle}</small>}{title}</h2>
          <button type="button" className="dr-close" ref={close} aria-label={w.close} onClick={closeDrill}>×</button>
        </header>
        <div className="dr-body swap" key={id}>
          {error ? (
            <div className="dr-fail"><p className="dr-note">{w.failed} {error}</p>
              <button type="button" className="btn" onClick={() => setTries(tries + 1)}>{w.retry}</button></div>
          ) : !body ? <LoadingPanel /> : (
            <>
              {body.total && (
                <div className="dr-total"><b>{fmt(body.total.value)}</b><span>{body.total.label}</span></div>
              )}
              {body.blocks.map((b, i) => <DrillBlock key={i} block={b} none={w.none} />)}
              {body.note && <p className="dr-note">{body.note}</p>}
            </>
          )}
        </div>
      </aside>
    </>,
    document.body,
  );
}

function DrillBlock({ block, none }: { block: Block; none: string }) {
  if (block.type === "facts") {
    return (
      <div className="dr-facts">
        {(block.items ?? []).map((f, i) => {
          const tone = f.tone ? ` ${String(f.tone)}` : "";
          const to = targetOf(f);
          const inner = <><span>{String(f.label)}</span><b>{fmt(f.value)}</b></>;
          return to
            ? <button type="button" key={i} className={`dr-fact${tone}`} onClick={() => openDrill(to, true)}>{inner}</button>
            : <div key={i} className={`dr-fact${tone}`}>{inner}</div>;
        })}
      </div>
    );
  }
  if (block.type === "bars") {
    return (
      <section className="dr-section">
        {block.title && <h3>{block.title}</h3>}
        <DayBars points={block.points ?? []} label={block.title ?? ""} onPick={(p) => openDrill({ kind: "day", key: String(p.iso) }, true)} />
      </section>
    );
  }
  const links = block.links ?? {};
  const cols = (block.cols ?? []).map((c) => (links[c.key]
    ? { ...c, render: (r: Row) => (r[c.key] ? <CellLink inside to={{ kind: links[c.key] as Target["kind"], key: String(r[c.key]) }}>{String(r[c.key])}</CellLink> : "—") }
    : c));
  return (
    <section className="dr-section">
      {block.title && <h3>{block.title}</h3>}
      <Table cols={cols} data={block.rows ?? []} limit={12} empty={none} open={(r) => targetOf(r)} inside />
    </section>
  );
}
