/* One kind of table (Sales, Products and prices, Stock, Purchase orders) as a card (monitor.js sheetCard, sheetChip):
   its state, what the file (or Google sheet) holds, which column is which, and — for those who manage settings — what
   can be done. A Google sheet changes in Google, so its card offers to open it there instead of a newer file. */
import { useEffect, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import type { MonitorKey } from "../texts";
import { CheckOut, type CheckState } from "./CheckReport";
import { moreTexts } from "./moreTexts";
import { fieldLabel, SheetFacts, SheetProblems } from "./parts";
import type { SheetCheck, SheetKind } from "./types";

/** The refusals the Connections page fixes (the Google key missing, not a key, or refused by Google). */
export const KEY_CODES = ["google.no_key", "google.bad_key", "google.refused_key"];

/** Where a table's Google sheet opens: the address read, else the one saved (an address, or a sheet's id). Never
 *  anything but a Google Sheets address. */
export function googleUrl(k: Pick<SheetKind, "table" | "summary">): string {
  const read = k.summary?.source?.url || "";
  const saved = (k.table?.source?.google || "").trim();
  const url = read || (/^[A-Za-z0-9_-]{20,128}$/.test(saved) ? `https://docs.google.com/spreadsheets/d/${saved}` : saved);
  return /^https:\/\/docs\.google\.com\/spreadsheets\//.test(url) ? url : "";
}

/** A refusal with, when the Connections page fixes it, the way there (the dialog that shows it closes on the way). */
export function Refusal({ text, code, onLeave }: { text: string; code?: string; onLeave?: () => void }) {
  const { lang } = useMonitor();
  return (
    <span>
      {text}
      {code && KEY_CODES.includes(code) ? (
        <>{" "}<a className="linky" href="#connections" onClick={() => onLeave?.()}>{moreTexts[lang].shToConnections}</a></>
      ) : null}
    </span>
  );
}

const MODES: Record<string, MonitorKey> = { real: "shModeReal", mock: "shModeMock", off: "shModeOff" };

function SheetChip({ k }: { k: SheetKind }) {
  const { t } = useMonitor();
  if (k.problem) return <span className="src err">{t.shProblem}</span>;
  if (k.active) return <span className="src real">{t.shActive}</span>;
  if (k.table) return <span className="src demo">{t.shSaved}</span>;
  return <span className="src none">{t.shNotSet}</span>;
}

export interface CardActions {
  use(k: SheetKind): void;
  columns(k: SheetKind): void;
  newer(k: SheetKind): void;
  stop(k: SheetKind): void;
}

/** `mainSet`: an extra table's main table is set (or this is a main one); `mainLabel`: that main table's name; `gen`:
 *  the page's readings that draw the cards afresh — a check shown on the card goes with the next one (as the old page
 *  lost it when it drew the cards again; the reading after an upload in the dialog keeps it, as the old page did). */
export function SheetCard({ k, mainSet, mainLabel, gen, actions }: {
  k: SheetKind;
  mainSet: boolean;
  mainLabel: string;
  gen: number;
  actions: CardActions;
}) {
  const { t, can, server, lang } = useMonitor();
  const m = moreTexts[lang];
  const [shown, setShown] = useState<{ gen: number; check: CheckState } | null>(null);
  const check = shown && shown.gen === gen ? shown.check : null;
  const checks = useRef(0);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  const manage = can("settings.manage");
  const google = Boolean(k.table?.source);
  const opens = google ? googleUrl(k) : "";
  const blocked = Boolean(k.main_kind) && !mainSet;
  const mode = k.system ? t[MODES[k.system.mode] || "shModeMock"] as string : "";
  const st = k.problem ? "keys" : k.active ? "real" : k.table ? "demo" : "off";

  async function runCheck() {
    if (!k.table) return;
    const mine = ++checks.current;                         // the last check started is the one shown
    const at = gen;
    setShown({ gen: at, check: { state: "running" } });
    try {
      const res = await server.post<SheetCheck>("/api/data/sheets/check", { kind: k.id, table: k.table }, lang);
      if (alive.current && mine === checks.current) setShown({ gen: at, check: { state: "done", res } });
    } catch (err) {
      if (alive.current && mine === checks.current) setShown({ gen: at, check: { state: "failed", message: errorText(err) } });
    }
  }

  return (
    <article className={`sys sheet-card st-${st}`} data-kind={k.id}>
      <header>
        <span className="sys-ico"><Icon name="table" /></span>
        <div className="sys-name"><b>{k.label}</b><small>{k.capability_name}</small></div>
        <SheetChip k={k} />
      </header>
      <div className="sys-body">
        {k.summary ? <p className="sheet-facts"><SheetFacts s={k.summary} withFile /></p> : <p className="note">{k.hint}</p>}
        {k.problem ? (
          <div className="hint-box bad"><Icon name="alert" className="i sm" /><Refusal text={k.problem} code={k.code} /></div>
        ) : null}
        <SheetProblems kind={k} s={k.summary} />
        {k.table ? (
          <div className="map-chips">
            {Object.entries(k.table.columns || {}).map(([field, col]) => (
              <span className="map-chip" key={field}><span>{fieldLabel(k, field)}</span><Icon name="right" className="i sm" /><b>{col}</b></span>
            ))}
          </div>
        ) : (
          <div className="keys">
            {k.fields.map((f) => (
              <span className={f.required ? "key need" : "key"} key={f.id}>{f.label}{f.required ? " *" : ""}</span>
            ))}
          </div>
        )}
        {blocked ? <p className="note">{fill(t.shNeedsMain, { main: mainLabel })}</p>
          : k.system && !k.active && k.main ? <p className="note">{fill(t.shNow, { name: k.system.name, mode })}</p> : null}
        <div className="sheet-out">{check ? <CheckOut check={check} kind={k} /> : null}</div>
      </div>
      {manage ? (
        <footer className="sys-actions">
          {k.table ? (
            <>
              {google ? null : (
                <button type="button" className="btn small primary" data-sheet="newer" onClick={() => actions.newer(k)}>
                  <Icon name="upload" className="i sm" />{t.shNewer}
                </button>
              )}
              <button type="button" className={google ? "btn small primary" : "btn small"} data-sheet="columns"
                      onClick={() => actions.columns(k)}>{t.shColumns}</button>
              {opens ? (
                <a className="btn small" data-sheet="open" href={opens} target="_blank" rel="noopener noreferrer">
                  <Icon name="external" className="i sm" />{m.shOpenGoogle}
                </a>
              ) : null}
              <button type="button" className="btn small" data-sheet="check" onClick={() => void runCheck()}>
                <Icon name="refresh" className="i sm" />{t.checkBtn}
              </button>
              <button type="button" className="btn small" data-sheet="stop" onClick={() => actions.stop(k)}>{t.shStop}</button>
            </>
          ) : (
            <button type="button" className={blocked ? "btn small" : "btn small primary"} data-sheet="use" disabled={blocked}
                    onClick={() => actions.use(k)}>
              <Icon name="table" className="i sm" />{t.shUse}
            </button>
          )}
        </footer>
      ) : null}
    </article>
  );
}
