/* The mapping dialog (monitor.js sheetDialog, sheetUpload, sheetPreview, sheetShow, sheetTable, sheetSync): 1. a file
   — uploaded here or one already in sheets/ — or a Google sheet — its address and range, read with the Google key
   saved on the Connections page — 2. its sheet, its header row and which column is which field, with the first rows to
   see it; then Check (the real connector asks the agents' questions) and Save and use. */
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import { ModalError } from "../Modal";
import { CheckOut, type CheckState } from "./CheckReport";
import { moreTexts } from "./moreTexts";
import { Busy, tn } from "./parts";
import { Refusal } from "./SheetCard";
import { useSheets, type SheetsStore } from "./store";
import type { GoogleState, SheetCheck, SheetDone, SheetKind, SheetPreview, SheetTable, SheetUploaded } from "./types";
import { markConnectionsStale } from "../connections/stale";

type Status =
  | { kind: "uploading"; name: string }
  | { kind: "reading" }
  | { kind: "ok"; text: string }
  | { kind: "bad"; text: string; code?: string };

/** Where the table is: a file in sheets/, or a Google sheet. */
type From = "file" | "google";

const MB = 1048576;

function StatusLine({ status, onLeave }: { status: Status; onLeave: () => void }) {
  const { t, lang } = useMonitor();
  if (status.kind === "uploading") return <p className="note"><Busy text={fill(t.shUploading, { name: status.name })} /></p>;
  if (status.kind === "reading") return <p className="note"><Busy text={moreTexts[lang].shReading} /></p>;
  if (status.kind === "ok") return <p className="ok-text"><Icon name="check" className="i sm" />{" "}{status.text}</p>;
  return (
    <p className="bad-text">
      <Icon name="alert" className="i sm" />{" "}<Refusal text={status.text} code={status.code} onLeave={onLeave} />
    </p>
  );
}

/** Before a Google sheet is read: whom to share it with, or that the key comes first (on the Connections page). */
function GoogleKeyLine({ google, onLeave }: { google: GoogleState | undefined; onLeave: () => void }) {
  const { lang } = useMonitor();
  const m = moreTexts[lang];
  if (google?.account) {
    const [before, after] = m.shShareFirst.split("{email}");
    return <p className="note share-with" id="sheet-share"><Icon name="people" className="i sm" /><span>{before}<code>{google.account}</code>{after}</span></p>;
  }
  return (
    <div className="hint-box bad" id="sheet-share">
      <Icon name="alert" className="i sm" />
      <span>
        {google?.problem || m.shNoKey}{" "}
        <a className="linky" href="#connections" onClick={onLeave}>{m.shToConnections}</a>
      </span>
    </div>
  );
}

/** Step 2, drawn afresh for every preview (as the old page replaced #sheet-map): the sheet and the header row keep
 *  what the person chose until the next preview comes; the columns are the dialog's. */
function Step2({ p, kind, cols, onCol, onSheet, onHeader }: {
  p: SheetPreview;
  kind: SheetKind;
  cols: Record<string, string>;
  onCol: (field: string, header: string) => void;
  onSheet: (name: string) => void;
  onHeader: (text: string) => boolean;
}) {
  const { t, f } = useMonitor();
  const header = useRef<HTMLInputElement>(null);
  const latest = useRef(onHeader);
  latest.current = onHeader;
  useEffect(() => {                                        // the field's "change": on leaving it, or an arrow click
    const el = header.current;
    if (!el) return;
    const changed = () => latest.current(el.value);
    el.addEventListener("change", changed);
    return () => el.removeEventListener("change", changed);
  }, []);
  const chosen = new Set(Object.values(cols).filter(Boolean));
  const on = (h: string | undefined) => (h !== undefined && chosen.has(h) ? "on" : undefined);
  return (
    <div className="sh-step">
      <h4>{t.shStep2}</h4>
      <div className="sheet-where">
        {p.sheets.length > 1 ? (
          <label className="field-row" htmlFor="sheet-pick">
            <span>{t.shSheet}</span>
            <select className="input" id="sheet-pick" defaultValue={p.sheet} onChange={(e) => onSheet(e.currentTarget.value)}>
              {p.sheets.map((name) => <option key={name} value={name}>{name}</option>)}
            </select>
          </label>
        ) : null}
        <label className="field-row" htmlFor="sheet-header">
          <span>{t.shHeaderRow}</span>
          <input className="input" id="sheet-header" type="number" min="1" max="30" defaultValue={p.header_row} ref={header}
                 onKeyDown={(e) => {
                   // Enter on another row reads the file again first (never a save with the old row's columns); on
                   // the row the mapping was read with, it saves as before (the form's own Enter)
                   if (e.key === "Enter" && onHeader(e.currentTarget.value)) e.preventDefault();
                 }} />
        </label>
      </div>
      <div className="map-grid">
        {kind.fields.map((field) => {
          const picked = cols[field.id] || "";
          // a Google sheet gives dates as day numbers: under a date field, a column of dates shows them as dates
          const values = picked ? (field.type === "date" && p.dates?.[picked]) || p.samples[picked] || [] : [];
          return (
            <label className="map-row" htmlFor={`map-${field.id}`} key={field.id}>
              <span>{field.label}{field.required ? <>{" "}<em>{t.shRequired}</em></> : null}</span>
              <select className="input" id={`map-${field.id}`} data-field={field.id} value={picked}
                      onChange={(e) => onCol(field.id, e.currentTarget.value)}>
                <option value="">{t.shNone}</option>
                {p.headers.map((h, i) => <option key={i} value={h}>{h}</option>)}
              </select>
              <small className="hint" data-sample={field.id}>{values.length ? fill(t.shExample, { v: values.join(", ") }) : ""}</small>
            </label>
          );
        })}
      </div>
      <div className="section-title">{t.shPreview} · {tn(t, f, "shRows", p.total)}</div>
      <div className="scroll-x">
        <table className="table mini-table sheet-table" id="sheet-table">
          <thead><tr>{p.headers.map((h, i) => <th key={i} data-col={h} className={on(h)}>{h}</th>)}</tr></thead>
          <tbody>
            {p.rows.slice(0, 5).map((row, r) => (
              <tr key={r}>
                {row.map((c, i) => (
                  <td key={i} data-col={p.headers[i]} className={on(p.headers[i])}>{c === null || c === undefined ? "" : String(c)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** `kind` as it was when the dialog opened (the page's newer data replaces it: another language); `table`: the saved
 *  mapping (Columns) or null (Use a spreadsheet); `reload`: the page reads the server again (`keepChecks`: without
 *  drawing the cards afresh). */
export function SheetDialog({ store, kind: opened, table, reload }: {
  store: SheetsStore;
  kind: SheetKind;
  table: SheetTable | null;
  reload: (keepChecks?: boolean) => void;
}) {
  const { t, lang, server, toast, closeModal, now } = useMonitor();
  const m = moreTexts[lang];
  const texts = useRef(t);                                 // the words when an answer comes (the language may change)
  texts.current = t;
  const { data } = useSheets(store);
  const kind = data?.kinds.find((k) => k.id === opened.id) ?? opened;
  const maxMb = data?.max_mb ?? 0;
  const [hasPicker] = useState(() => (store.get().data?.files.length ?? 0) > 0);   // as the dialog opened
  const [added, setAdded] = useState<string[]>([]);       // files uploaded here: listed whatever the page reads later
  const [existing, setExisting] = useState(table?.file ?? "");
  const [status, setStatus] = useState<Status | null>(null);
  const [preview, setPreview] = useState<SheetPreview | null>(null);
  const [shown, setShown] = useState(0);
  const [cols, setCols] = useState<Record<string, string>>({});
  const [result, setResult] = useState<CheckState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [from, setFrom] = useState<From>(table?.source ? "google" : "file");
  const [address, setAddress] = useState(table?.source?.google ?? "");
  const [range, setRange] = useState(table?.source?.range ?? "");
  const addressInput = useRef<HTMLInputElement>(null);
  const header = useRef<number | null>(table && table.header_row ? table.header_row : null);
  const committed = useRef("");                            // the header row text the last preview was asked with
  const shownRow = useRef("");                             // the header row of the mapping shown
  const shows = useRef(0);                                 // only the last upload or preview asked for is shown
  const checks = useRef(0);                                // only the last check, of the mapping shown, is shown
  const alive = useRef(true);
  const zone = useRef<HTMLLabelElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const names = data?.files.map((x) => x.name) ?? [];
  const files = names.concat(added.filter((name) => !names.includes(name)));
  const ready = Boolean(preview) && kind.fields.every((field) => !field.required || cols[field.id]);
  const why = preview && !ready ? t.shFill : undefined;

  function show(p: SheetPreview) {
    const same = Boolean(table && (p.google ? table.source?.google === p.google.google : !table.source && table.file === p.file)
      && (!table.sheet || table.sheet === p.sheet));
    const wanted = (same && table?.columns) || p.guess || {};
    const picked: Record<string, string> = {};
    for (const field of kind.fields) {
      const h = wanted[field.id] || "";
      picked[field.id] = p.headers.includes(h) ? h : "";
    }
    checks.current += 1;                                   // a check still running was for the mapping before
    committed.current = shownRow.current = String(p.header_row);
    setPreview(p);
    setCols(picked);
    setResult(null);
    setShown((n) => n + 1);
  }

  function sheetTable(p: SheetPreview): SheetTable {
    const columns: Record<string, string> = {};
    for (const field of kind.fields) {
      if (cols[field.id]) columns[field.id] = cols[field.id];
    }
    const out: SheetTable = p.google
      ? { source: { google: p.google.google, ...(p.google.range ? { range: p.google.range } : {}) }, sheet: p.sheet, columns }
      : { file: p.file, sheet: p.sheet, columns };
    if (header.current) out.header_row = header.current;
    return out;
  }

  async function previewFile(file: string, sheet?: string | null, headerRow?: number | null) {
    if (!file) return;
    const mine = ++shows.current;
    try {
      const p = await server.post<SheetPreview>("/api/data/sheets/preview",
        { file, sheet: sheet || "", header_row: headerRow || null, kind: kind.id }, lang);
      if (!alive.current || mine !== shows.current) return;
      setStatus(null);
      show(p);
    } catch (err) {
      if (!alive.current || mine !== shows.current) return;
      committed.current = shownRow.current;                // Enter on the row typed asks again; it does not save
      setStatus({ kind: "bad", text: errorText(err) });
    }
  }

  /** A Google sheet read with the saved key: its address and range as the person gave them (the sheet and header row
   *  when chosen again); what Google said, in the page's words, when it cannot be read. */
  async function previewGoogle(google: string, cells: string, sheet?: string | null, headerRow?: number | null) {
    if (!google.trim()) return;
    const mine = ++shows.current;
    setStatus({ kind: "reading" });
    try {
      const p = await server.post<SheetPreview>("/api/data/sheets/preview",
        { google: google.trim(), range: cells.trim(), sheet: sheet || "", header_row: headerRow || null, kind: kind.id }, lang);
      if (!alive.current || mine !== shows.current) return;
      setStatus({ kind: "ok", text: fill(moreTexts[lang].shReadOk, { title: p.google?.title ?? "" }) });
      show(p);
    } catch (err) {
      if (!alive.current || mine !== shows.current) return;
      committed.current = shownRow.current;
      setStatus({ kind: "bad", text: errorText(err), code: err instanceof ApiError ? err.code : "" });
    }
  }

  /** The table shown, read again with another sheet or header row: from where it came. */
  function previewAgain(p: SheetPreview, sheet?: string | null, headerRow?: number | null) {
    if (p.google) void previewGoogle(p.google.google, p.google.range ?? "", sheet, headerRow);
    else void previewFile(p.file, sheet, headerRow);
  }

  function readGoogle() {
    header.current = null;
    void previewGoogle(address, range);
  }

  /** File or Google sheet: what was read for the other one goes (and an answer still coming for it is dropped); back
   *  to a file already chosen in the list, that file is read again. */
  function choose(next: From) {
    if (next === from) return;
    shows.current += 1;
    checks.current += 1;
    header.current = null;
    setFrom(next);
    setPreview(null);
    setStatus(null);
    setResult(null);
    setCols({});
    if (next === "file" && existing) void previewFile(existing);
  }

  async function upload(file: File | null | undefined) {
    if (!file) return;
    if (maxMb && file.size > maxMb * MB) {                 // the server would refuse it after the whole upload
      setStatus({ kind: "bad", text: fill(moreTexts[lang].shTooBig, { mb: maxMb }) });
      return;
    }
    const mine = ++shows.current;
    setStatus({ kind: "uploading", name: file.name });
    try {
      const res = await server.upload<SheetUploaded>(
        `/api/data/sheets/upload?lang=${lang}&name=${encodeURIComponent(file.name)}&kind=${encodeURIComponent(kind.id)}`, file);
      // The page lists it at once, and the next dialog offers it, even if the folder cannot be read again; that
      // reading leaves the cards' checks, as the old page did not draw them for an upload.
      store.addFile({ name: res.file, size: file.size, modified: now() / 1000, used_by: [] });
      reload(true);
      if (!alive.current) return;
      setAdded((old) => (old.includes(res.file) ? old : [...old, res.file]));
      if (mine !== shows.current) return;
      setStatus({ kind: "ok", text: res.message });
      if (hasPicker) setExisting(res.file);
      header.current = null;
      show(res);
    } catch (err) {
      if (alive.current && mine === shows.current) setStatus({ kind: "bad", text: errorText(err) });
    }
  }

  function pickExisting(name: string) {
    setExisting(name);
    if (!name) return;
    header.current = null;
    void previewFile(name);
  }

  function pickSheet(name: string) {
    if (!preview) return;
    header.current = null;
    previewAgain(preview, name);
  }

  /** Another header row typed: the file is read again with it (true); the row already asked for: nothing (false). */
  function pickHeader(text: string): boolean {
    if (!preview || text === committed.current) return false;
    committed.current = text;
    header.current = Math.max(1, Math.min(30, Number(text) || 1));
    previewAgain(preview, preview.sheet, header.current);
    return true;
  }

  async function runCheck() {
    if (!preview) return;
    const mine = ++checks.current;
    setResult({ state: "running" });
    try {
      const res = await server.post<SheetCheck>("/api/data/sheets/check", { kind: kind.id, table: sheetTable(preview) }, lang);
      if (alive.current && mine === checks.current) setResult({ state: "done", res });
    } catch (err) {
      if (alive.current && mine === checks.current) setResult({ state: "failed", message: errorText(err) });
    }
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!preview || !ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await server.post<SheetDone>("/api/data/sheets/save", { kind: kind.id, table: sheetTable(preview) }, lang);
      closeModal();
      toast(res.message + (res.restarted ? ` ${texts.current.restarted}` : ""));
      markConnectionsStale();                               // the system that answers now: a spreadsheet
      reload();
    } catch (err) {
      if (alive.current) setError(errorText(err));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  useEffect(() => {
    alive.current = true;
    // The drop zone takes the focus once the dialog has noted where it was (it gives it back on closing): Enter
    // chooses a file, and the button behind the dialog no longer opens it again.
    const timer = window.setTimeout(() => (zone.current ?? addressInput.current)?.focus(), 0);
    if (table?.source) void previewGoogle(table.source.google, table.source.range ?? "", table.sheet, table.header_row);
    else if (table?.file) void previewFile(table.file, table.sheet, table.header_row);
    // A file dropped beside the zone would make the browser open it and leave the monitor (text and links still
    // drop where they did).
    const outside = (e: DragEvent) => {
      if (!Array.from(e.dataTransfer?.types ?? []).includes("Files")) return;
      if (zone.current && e.target instanceof Node && zone.current.contains(e.target)) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "none";
    };
    window.addEventListener("dragover", outside);
    window.addEventListener("drop", outside);
    return () => {
      alive.current = false;
      window.clearTimeout(timer);
      window.removeEventListener("dragover", outside);
      window.removeEventListener("drop", outside);
    };
  }, []);                                                  // once, as the dialog opens

  return (
    <>
      <h3>{fill(t.shDlgTitle, { kind: kind.label })}</h3>
      <p className="lead">{kind.hint}</p>
      <ModalError text={error} />
      <form className="sheet-form" onSubmit={submit}>
        <div className="sh-step">
          <h4>{from === "google" ? m.shStepGoogle : t.shStep1}</h4>
          <div className="seg sh-from" role="group" aria-label={m.shFrom}>
            <button type="button" className={from === "file" ? "on" : undefined} aria-pressed={from === "file"}
                    data-from="file" onClick={() => choose("file")}>{m.shFromFile}</button>
            <button type="button" className={from === "google" ? "on" : undefined} aria-pressed={from === "google"}
                    data-from="google" onClick={() => choose("google")}>{m.shFromGoogle}</button>
          </div>
          {from === "file" ? (
            <>
              <label className={over ? "drop compact over" : "drop compact"} id="sheet-drop" ref={zone} tabIndex={0}
                     onKeyDown={(e) => {
                       if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
                       e.preventDefault();
                       fileInput.current?.click();
                     }}
                     onDragOver={(e) => {
                       e.preventDefault();
                       setOver(true);
                     }}
                     onDragLeave={(e) => {
                       if (!(e.relatedTarget instanceof Node && e.currentTarget.contains(e.relatedTarget))) setOver(false);
                     }}
                     onDrop={(e) => {
                       e.preventDefault();
                       setOver(false);
                       void upload(e.dataTransfer?.files?.[0]);
                     }}>
                <Icon name="upload" className="i lg" />
                <span>{t.shDrop}{" "}<u>{t.shChoose}</u></span>
                <input type="file" id="sheet-file" hidden accept=".xlsx,.csv" ref={fileInput}
                       onChange={(e) => {
                         const file = e.currentTarget.files?.[0];
                         e.currentTarget.value = "";            // the same file chosen again is a new choice
                         void upload(file);
                       }} />
              </label>
              <small className="hint">{fill(t.shMaxSize, { mb: maxMb })}</small>
              {hasPicker ? (
                <label className="field-row" htmlFor="sheet-existing">
                  <span>{t.shOrExisting}</span>
                  <select className="input" id="sheet-existing" value={existing} onChange={(e) => pickExisting(e.currentTarget.value)}>
                    <option value="">{t.shPickFile}</option>
                    {files.map((name) => <option key={name} value={name}>{name}</option>)}
                  </select>
                </label>
              ) : null}
            </>
          ) : (
            <div className="sh-google">
              <GoogleKeyLine google={data?.google} onLeave={closeModal} />
              <label className="field-row" htmlFor="sheet-address">
                <span>{m.shAddress}</span>
                <input className="input" id="sheet-address" type="url" inputMode="url" ref={addressInput} value={address}
                       spellCheck={false} autoComplete="off" placeholder="https://docs.google.com/spreadsheets/d/…"
                       onChange={(e) => setAddress(e.currentTarget.value)}
                       onKeyDown={(e) => {
                         if (e.key !== "Enter") return;            // Enter reads the sheet; it never saves
                         e.preventDefault();
                         readGoogle();
                       }} />
                <small className="hint">{m.shAddressHint}</small>
              </label>
              <div className="sheet-where">
                <label className="field-row" htmlFor="sheet-range">
                  <span>{m.shRange}</span>
                  <input className="input" id="sheet-range" value={range} spellCheck={false} autoComplete="off"
                         placeholder="Sheet1!A1:Z" onChange={(e) => setRange(e.currentTarget.value)}
                         onKeyDown={(e) => {
                           if (e.key !== "Enter") return;
                           e.preventDefault();
                           readGoogle();
                         }} />
                  <small className="hint">{m.shRangeHint}</small>
                </label>
              </div>
              <button type="button" className="btn" id="sheet-read" disabled={!address.trim() || status?.kind === "reading"}
                      onClick={readGoogle}>
                <Icon name="table" className="i sm" />{m.shRead}
              </button>
            </div>
          )}
          <div id="sheet-status">{status ? <StatusLine status={status} onLeave={closeModal} /> : null}</div>
        </div>
        <div id="sheet-map">
          {preview ? (
            <Step2 key={shown} p={preview} kind={kind} cols={cols} onSheet={pickSheet} onHeader={pickHeader}
                   onCol={(field, h) => setCols((old) => ({ ...old, [field]: h }))} />
          ) : null}
        </div>
        <div id="sheet-result">{result ? <CheckOut check={result} kind={kind} /> : null}</div>
        <div className="actions">
          <button type="button" className="btn" onClick={closeModal}>{t.cancel}</button>
          <button type="button" className="btn" id="sheet-try" disabled={!ready} title={why} onClick={() => void runCheck()}>
            <Icon name="refresh" className="i sm" />{t.checkBtn}
          </button>
          <button type="submit" className="btn primary" id="sheet-save" disabled={!ready || busy} title={why}>{t.shSave}</button>
        </div>
      </form>
    </>
  );
}
