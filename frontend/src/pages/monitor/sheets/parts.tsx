/* The small parts of the Spreadsheets page (monitor.js tn, fieldLabel, sheetFacts, sheetProblems): what a table holds,
   in one line, and the rows it could not read. */
import { Fragment, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { useTick } from "../bits";
import { useMonitor } from "../context";
import type { Format } from "../format";
import type { MonitorKey, MonitorTexts } from "../texts";
import { moreTexts } from "./moreTexts";
import type { SheetKind, SheetSummary } from "./types";

/** The tile of a file's type, as the Knowledge page draws it. */
export const TYPE_ICON: Record<string, string> = { ".pdf": "PDF", ".docx": "DOC", ".xlsx": "XLS", ".csv": "CSV", ".md": "MD", ".txt": "TXT" };

type Plural = "shRows" | "shReadSummary" | "shBranches" | "shProducts" | "shDocuments" | "shSuppliers";

/** "1 row" / "5 rows": the "…1" text when there is one and this language has it (Uzbek repeats the plural). */
export function tn(t: MonitorTexts, f: Format, key: Plural, n: number): string {
  const one = `${key}1` as MonitorKey;
  const text = n === 1 && t[one] !== undefined ? (t[one] as string) : t[key];
  return fill(text, { n: f.num(n), rows: f.num(n) });
}

/** A field's label in this kind of table, or its id when the kind does not know it. */
export function fieldLabel(kind: Pick<SheetKind, "fields">, id: string): string {
  return kind.fields.find((x) => x.id === id)?.label ?? id;
}

/** A moment the server gives in epoch seconds, as ISO text ("" when it is not a time). */
export function isoOf(seconds: number | null | undefined): string {
  return typeof seconds === "number" && Number.isFinite(seconds) ? new Date(seconds * 1000).toISOString() : "";
}

/** "saved 5 min ago" (a Google sheet: "read 5 min ago" — Google saves every change itself), kept up to date. */
function Updated({ at, read }: { at: number; read: boolean }) {
  const { t, f, lang } = useMonitor();
  useTick(30000);
  return <>{fill(read ? moreTexts[lang].shReadAgo : t.shUpdated, { t: f.ago(isoOf(at)) })}</>;
}

const COUNTS: [keyof SheetSummary, Plural][] = [
  ["branches", "shBranches"], ["products", "shProducts"], ["documents", "shDocuments"], ["suppliers", "shSuppliers"],
];

/** "sales.xlsx · Sheet1 · 120 rows · 2026-09-01 — 2026-09-30 · 3 branches · saved 5 min ago" on a card (withFile), or
 *  "Read 120 rows · …" over a check's result. */
export function SheetFacts({ s, withFile }: { s: SheetSummary; withFile: boolean }) {
  const { t, f } = useMonitor();
  const parts: ReactNode[] = [];
  if (withFile) parts.push(<><b>{s.file}</b>{s.sheet ? ` · ${s.sheet}` : ""}</>);
  parts.push(tn(t, f, withFile ? "shRows" : "shReadSummary", s.rows));
  if (s.from) parts.push(fill(t.shPeriod, { from: s.from, until: s.until ?? "" }));
  for (const [key, label] of COUNTS) {
    if (s[key] !== undefined) parts.push(tn(t, f, label, s[key] as number));
  }
  if (withFile) parts.push(<Updated at={s.updated} read={Boolean(s.source)} />);
  return <>{parts.map((part, i) => <Fragment key={i}>{i ? " · " : ""}{part}</Fragment>)}</>;
}

/** The rows left out and the values that could not be read (nothing when all were read). */
export function SheetProblems({ kind, s }: { kind: Pick<SheetKind, "fields">; s: SheetSummary | undefined }) {
  const { t, f } = useMonitor();
  if (!s) return null;
  const lines: string[] = [];
  if (s.skipped) lines.push(s.skipped === 1 ? t.shSkipped1 : fill(t.shSkipped, { n: f.num(s.skipped) }));
  for (const [field, n] of Object.entries(s.bad || {})) {
    lines.push(fill(n === 1 ? t.shBad1 : t.shBad, { field: fieldLabel(kind, field), n: f.num(n), row: (s.first_bad || {})[field] ?? "" }));
  }
  if (!lines.length) return null;
  return (
    <ul className="sheet-warn">
      {lines.map((line, i) => <li key={i}><Icon name="alert" className="i sm" /><span>{line}</span></li>)}
    </ul>
  );
}

/** Three bouncing dots, then what is happening. */
export function Busy({ text }: { text: string }) {
  return <><span className="typing"><i /><i /><i /></span>{" "}{text}</>;
}
