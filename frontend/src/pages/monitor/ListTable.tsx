/* A long list on a warehouse or procurement page: its main columns (the others on a press), found by any words, sorted
   by any column, and taken away as an Excel file with every column (POST /api/lists/xlsx: the server only writes the rows
   it is sent). On a phone each row is a card (.tm-stack). A column gives `value` (what is found, sorted and written to Excel: numbers stay numbers) and, when
   the page shows it otherwise, `cell`. With `onRow` a row opens what it is about (a product's card): a click, or Enter on
   a row reached with Tab. With `copyCells` a press on a cell copies its value (as Excel's Ctrl+C on one cell), and
   the page says so; a link, a button or a list inside the cell keeps its own press. */
import { useMemo, useState, type ReactNode } from "react";
import { Icon } from "../../components/Icon";
import { postForFile } from "../../lib/api";
import { fill } from "../../lib/i18n";
import { useMonitor } from "./context";

export type Cell = string | number | null | undefined;

export interface Column<R> {
  key: string;
  label: string;
  value: (row: R) => Cell;
  cell?: (row: R) => ReactNode;
  /** a number: right-aligned, tabular */
  right?: boolean;
  /** the row's name: on top of a phone's card, without a label */
  main?: boolean;
  /** more classes on the cell (a red number) */
  cls?: (row: R) => string | undefined;
  /** not one of the main columns: shown on a press, always in Excel */
  extra?: boolean;
}

const WORDS = {
  en: { find: "Find in this list", found: "{n} of {all}", all: "{all} rows", excel: "Excel", excelTitle: "Download this list as an Excel file",
    failed: "The file could not be made. Try again.", none: "Nothing found", sortBy: "Sort by {c}", more: "All columns", less: "Main columns",
    copy: "Press to copy", copied: "Copied: {v}", notCopied: "Could not copy: select the text and copy it" },
  uz: { find: "Roʻyxatdan qidirish", found: "{all} tadan {n} ta", all: "{all} ta qator", excel: "Excel", excelTitle: "Shu roʻyxatni Excel fayl qilib yuklab olish",
    failed: "Fayl tayyorlanmadi. Qayta urinib koʻring.", none: "Hech narsa topilmadi", sortBy: "{c} boʻyicha saralash", more: "Barcha ustunlar", less: "Asosiy ustunlar",
    copy: "Nusxa olish uchun bosing", copied: "Nusxa olindi: {v}", notCopied: "Nusxa olinmadi: matnni belgilab nusxa oling" },
};

/** Lower case, one kind of apostrophe: «Qoʻqon», «Qo'qon» and «qo‘qon» are one word. */
export function folded(text: Cell): string {
  return String(text ?? "").toLowerCase().replace(/[‘’ʻʼ`]/g, "'");
}

/** The rows holding every word asked, in any of the columns. */
export function found<R>(rows: readonly R[], columns: readonly Column<R>[], asked: string): R[] {
  const words = folded(asked).split(/\s+/).filter(Boolean);
  if (!words.length) return [...rows];
  return rows.filter((r) => {
    const line = columns.map((c) => folded(c.value(r))).join(" ");
    return words.every((w) => line.includes(w));
  });
}

/** Sorted by one column: numbers by size, words by the alphabet, what is not known always last. */
export function sorted<R>(rows: readonly R[], column: Column<R> | undefined, dir: 1 | -1): R[] {
  if (!column) return [...rows];
  const blank = (v: Cell) => v === null || v === undefined || v === "";
  return [...rows].sort((a, b) => {
    const x = column.value(a);
    const y = column.value(b);
    if (blank(x) || blank(y)) return blank(x) === blank(y) ? 0 : blank(x) ? 1 : -1;
    if (typeof x === "number" && typeof y === "number") return (x - y) * dir;
    return String(x).localeCompare(String(y)) * dir;
  });
}

/** The columns that hold something: one with no value in any row (a system not connected) only pushes the table wide. */
export function filled<R>(rows: readonly R[], columns: readonly Column<R>[]): readonly Column<R>[] {
  if (!rows.length) return columns;
  return columns.filter((c) => c.main || rows.some((r) => {
    const v = c.value(r);
    return v !== null && v !== undefined && v !== "";
  }));
}

async function download(name: string, columns: readonly Column<unknown>[], rows: readonly unknown[]): Promise<void> {
  const blob = await postForFile("/api/lists/xlsx", { name, header: columns.map((c) => c.label),
    rows: rows.map((r) => columns.map((c) => c.value(r) ?? null)) });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${name}.xlsx`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** A value to the clipboard: the browser's own way, else the old one (a page not on https). */
async function toClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* the old way below */
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.className = "lt-clip";
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  area.remove();
  return ok;
}

export function ListTable<R>({ id, file, rows, columns: every, rowKey, tools, rowClass, noFind = false, empty, onRow, copyCells = false }: {
  id?: string;
  file: string;
  rows: readonly R[];
  columns: readonly Column<R>[];
  rowKey: (row: R) => string;
  tools?: ReactNode;
  rowClass?: (row: R) => string | undefined;
  /** the page has its own search */
  noFind?: boolean;
  empty?: string;
  /** what a press on a row opens */
  onRow?: (row: R) => void;
  /** a press on a cell copies its value */
  copyCells?: boolean;
}) {
  const { lang, toast } = useMonitor();
  const w = WORDS[lang];
  const [asked, setAsked] = useState("");
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [wide, setWide] = useState(false);
  const [picked, setPicked] = useState("");                 // the cell last copied (copyCells), framed as Excel's
  const columns = useMemo(() => filled(rows, every), [rows, every]);
  const seen = wide ? columns : columns.filter((c) => !c.extra);
  const shown = useMemo(() => {
    const column = sort ? columns.find((c) => c.key === sort.key) : undefined;
    return sorted(found(rows, columns, asked), column, sort?.dir ?? 1);
  }, [rows, columns, asked, sort]);
  // first the most (a number) or A to Z (a word), then the other way, then the order the server chose
  const press = (c: Column<R>) => {
    const first: 1 | -1 = c.right ? -1 : 1;
    setSort(!sort || sort.key !== c.key ? { key: c.key, dir: first } : sort.dir === first ? { key: c.key, dir: first === 1 ? -1 : 1 } : null);
  };
  const copy = (value: Cell) => {
    const text = String(value ?? "").trim();
    if (!text) return;
    toClipboard(text).then((ok) => toast(ok ? fill(w.copied, { v: text.length > 40 ? `${text.slice(0, 40)}…` : text }) : w.notCopied));
  };
  const excel = () => {
    setBusy(true);
    setFailed(false);
    download(file, columns as readonly Column<unknown>[], shown).catch(() => setFailed(true)).finally(() => setBusy(false));
  };
  return (
    <div className="lt">
      <div className="lt-bar">
        {!noFind && (
          <label className="lt-find">
            <Icon name="search" />
            <input type="search" value={asked} placeholder={w.find} aria-label={w.find} onChange={(e) => setAsked(e.target.value)} />
          </label>
        )}
        <span className="lt-count" aria-live="polite">
          {asked ? fill(w.found, { n: shown.length, all: rows.length }) : fill(w.all, { all: rows.length })}
        </span>
        {tools && <span className="lt-tools">{tools}</span>}
        <span className="lt-end">
          {columns.length > seen.length || wide ? (
            <button type="button" className="lt-btn lt-wide" aria-pressed={wide} onClick={() => setWide(!wide)}>{wide ? w.less : w.more}</button>
          ) : null}
          <button type="button" className="lt-btn lt-excel" title={w.excelTitle} disabled={busy || !shown.length} onClick={excel}>
            <Icon name="doc" /><span>{w.excel}</span>
          </button>
        </span>
      </div>
      {failed && <p className="note tm-feed bad" role="alert">{w.failed}</p>}
      {shown.length ? (
        <div className="scroll-x lt-scroll">
          <table className="table sl-table tm-table tm-stack lt-table" id={id}>
            <thead>
              <tr>
                {seen.map((c) => {
                  const on = sort?.key === c.key;
                  return (
                    <th key={c.key} className={c.right ? "r" : undefined} aria-sort={!on ? "none" : sort!.dir === 1 ? "ascending" : "descending"}>
                      <button type="button" className={`lt-sort${on ? " on" : ""}`} title={fill(w.sortBy, { c: c.label })} onClick={() => press(c)}>
                        {c.label}<i className={on && sort!.dir === 1 ? "up" : "down"} aria-hidden="true" />
                      </button>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={rowKey(r)} className={[rowClass?.(r), onRow ? "lt-click" : ""].filter(Boolean).join(" ") || undefined}
                    tabIndex={onRow ? 0 : undefined}
                    onClick={onRow ? (e) => { if (!(e.target as HTMLElement).closest("a, button, input, select")) onRow(r); } : undefined}
                    onKeyDown={onRow ? (e) => { if (e.key === "Enter" && e.target === e.currentTarget) { e.preventDefault(); onRow(r); } } : undefined}>
                  {seen.map((c) => {
                    const cls = [c.main ? "tm-name" : "", c.right ? "r" : "", c.cls?.(r) || ""].filter(Boolean).join(" ") || undefined;
                    return (
                      <td key={c.key}
                          className={copyCells ? [cls, "lt-copy", picked === `${rowKey(r)}|${c.key}` ? "lt-picked" : ""].filter(Boolean).join(" ") : cls}
                          data-label={c.main ? undefined : c.label} title={copyCells ? w.copy : undefined}
                          onClick={copyCells ? (e) => {
                            if ((e.target as HTMLElement).closest("a, button, input, select")) return;
                            setPicked(`${rowKey(r)}|${c.key}`);
                            copy(c.value(r));
                          } : undefined}>
                        {c.cell ? c.cell(r) : c.main ? <b>{c.value(r)}</b> : c.value(r) ?? "—"}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="note tm-empty">{asked ? w.none : empty ?? w.none}</p>}
    </div>
  );
}
