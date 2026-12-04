/* The Spreadsheets page (#sheets, monitor.js loadSheets, renderSheets, sheetAction, sheetReplace): a company that keeps
   sales, stock, prices or purchase orders in Excel or CSV says which column is which, checks it with the real `sheets`
   connector, and saves it — the agents then answer from the file. A newer copy of a file in use can be uploaded in
   place; the files in <company>/sheets/ are listed, and an unused one can be deleted. Every label, hint and sentence
   comes from the server in the page's language, so a language switch reads it again. */
import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { fill } from "../../../lib/i18n";
import { Ago, errorText, LoadingPanel } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import { ConfirmDialog } from "../Modal";
import { moreTexts } from "./moreTexts";
import { isoOf, TYPE_ICON } from "./parts";
import { SheetCard, type CardActions } from "./SheetCard";
import { SheetDialog } from "./SheetDialog";
import { makeSheetsStore, useSheets } from "./store";
import type { SheetDone, SheetFile, SheetKind, SheetsOverview } from "./types";
import { markConnectionsStale } from "../connections/stale";

const MB = 1048576;

function FileRow({ file, kinds, onDelete }: { file: SheetFile; kinds: SheetKind[]; onDelete: (name: string) => void }) {
  const { t, f, can } = useMonitor();
  const ext = (file.name.match(/\.[^.]+$/) || [""])[0].toLowerCase();
  const used = file.used_by.map((id) => kinds.find((k) => k.id === id)?.label ?? id).join(", ");
  return (
    <div className="doc" data-file={file.name}>
      <span className={`doc-ico t-${ext.slice(1)}`}>{TYPE_ICON[ext] || "FILE"}</span>
      <div className="doc-name"><b>{file.name}</b><small>{f.size(file.size)} · <Ago iso={isoOf(file.modified)} /></small></div>
      <span className={used ? "src real" : "src none"}>{used ? fill(t.shUsedBy, { k: used }) : t.shUnused}</span>
      {can("settings.manage") && !used ? (
        <button type="button" className="icon-btn" data-sheet-file="delete" title={t.knDelete} aria-label={t.knDelete}
                onClick={() => onDelete(file.name)}>
          <Icon name="trash" />
        </button>
      ) : null}
    </div>
  );
}

export function SheetsView({ active, visit }: ViewProps) {
  const { t, lang, server, problem, toast, openModal, closeModal } = useMonitor();
  const [store] = useState(makeSheetsStore);
  const { data, gen } = useSheets(store);
  const now = useRef({ t, lang });                         // what a dialog's answer uses: the page as it is then
  now.current = { t, lang };

  const loads = useRef(0);
  const owed = useRef(false);                              // a reading that redraws the cards is still to be shown
  /** `keepChecks`: the reading after an upload in the dialog, which the old page did not draw (the cards' checks stay);
   *  a reading that redraws, dropped for a later one, passes the redraw on to it. */
  const load = useCallback(async (keepChecks = false) => {
    const mine = ++loads.current;                          // only the last one asked for is shown
    const redraw = !keepChecks || owed.current;
    owed.current = redraw;
    try {
      const found = await server.get<SheetsOverview>("/api/data/sheets", lang);
      if (mine !== loads.current) return;
      owed.current = false;
      store.set(found, { keepChecks: !redraw });
      problem("sheets", null);
    } catch (err) {
      if (mine !== loads.current) return;
      owed.current = false;
      if (!(err instanceof ApiError && err.status === 401)) problem("sheets", err);
    }
  }, [server, lang, problem, store]);
  const latest = useRef(load);
  latest.current = load;
  const reload = useCallback((keepChecks?: boolean) => void latest.current(keepChecks), []);

  useEffect(() => {                                        // every visit, and again in another language
    if (active) void load(false);
  }, [active, visit, load]);

  /* ---------------------------------------------------------------- a newer copy of a file in use */
  const replaceInput = useRef<HTMLInputElement>(null);
  const replaceKind = useRef("");
  async function replace(input: HTMLInputElement) {
    const file = input.files?.[0];
    const kind = replaceKind.current;
    input.value = "";                                      // the same file chosen again is a new choice
    if (!file || !kind) return;
    const max = store.get().data?.max_mb;
    if (max && file.size > max * MB) {                     // the server would refuse it after the whole upload
      toast(fill(moreTexts[lang].shTooBig, { mb: max }));
      return;
    }
    toast(fill(t.shUploading, { name: file.name }));
    try {
      const res = await server.upload<SheetDone>(
        `/api/data/sheets/replace?lang=${lang}&kind=${encodeURIComponent(kind)}&name=${encodeURIComponent(file.name)}`, file);
      toast(res.message);
    } catch (err) {
      toast(errorText(err));
    }
    reload();
  }

  const actions: CardActions = {
    use: (k) => openModal(<SheetDialog store={store} kind={k} table={null} reload={reload} />, { wide: true }),
    columns: (k) => openModal(<SheetDialog store={store} kind={k} table={k.table} reload={reload} />, { wide: true }),
    newer: (k) => {
      replaceKind.current = k.id;
      replaceInput.current?.click();
    },
    stop: (k) => openModal(
      <ConfirmDialog
        title={fill(t.shStopTitle, { kind: k.label })}
        lead={k.main ? fill(t.shStopLead, { cap: k.capability_name }) : t.shStopExtraLead}
        go={t.shStop}
        tone="danger"
        action={async () => {
          const res = await server.post<SheetDone>("/api/data/sheets/remove", { kind: k.id }, now.current.lang);
          closeModal();
          toast(res.message + (res.restarted ? ` ${now.current.t.restarted}` : ""));
          markConnectionsStale();
          reload();
        }}
      />,
    ),
  };

  function deleteFile(name: string) {
    openModal(
      <ConfirmDialog
        title={fill(t.shDeleteTitle, { name })}
        lead={t.shDeleteLead}
        go={t.knDelete}
        tone="danger"
        action={async () => {
          await server.post<SheetDone>("/api/data/sheets/delete", { file: name }, now.current.lang);
          closeModal();
          reload();
        }}
      />,
    );
  }

  const set = new Set((data?.kinds ?? []).filter((k) => k.table).map((k) => k.id));
  return (
    <>
      <div id="sheets-page">
        {!data ? <LoadingPanel /> : (
          <>
            <p className="page-lead">{t.shLead}</p>
            <div className="systems">
              {data.kinds.map((k) => (
                <SheetCard key={k.id} k={k} gen={gen} actions={actions} mainSet={!k.main_kind || set.has(k.main_kind)}
                           mainLabel={k.main_kind ? data.kinds.find((x) => x.id === k.main_kind)?.label ?? k.main_kind : ""} />
              ))}
            </div>
            {data.files.length ? (
              <section className="panel">
                <div className="panel-head"><h3>{t.shFiles} · {data.files.length}</h3></div>
                <div className="doc-list">
                  {data.files.map((file) => <FileRow key={file.name} file={file} kinds={data.kinds} onDelete={deleteFile} />)}
                </div>
              </section>
            ) : null}
          </>
        )}
      </div>
      <input type="file" id="sheet-replace" hidden accept=".xlsx,.csv" ref={replaceInput}
             onChange={(e) => void replace(e.currentTarget)} />
    </>
  );
}
