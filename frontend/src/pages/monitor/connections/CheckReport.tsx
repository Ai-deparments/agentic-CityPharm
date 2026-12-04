/* What a check of a system said (monitor.js checkReport, sampleTable, runCheck's boxes): each question it asked, how
   it went, and the first rows it answered. The old page had ONE checkReport for the Connections cards, the Connect
   dialog and the Spreadsheets page's check (sheetCheck: res.report), so this is the one to share: CheckReport and
   SampleTable take any report of that shape (sheets/types.ts's CheckReportData fits) and read exactly as before —
   "{n} rows", "{n} questions failed." and "not in your spreadsheets" for every system's question without data. */
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { useMonitor } from "../context";
import type { CheckTool } from "./types";

/** What a report shows: whether every question was answered, the system's name, the keys missing, the questions;
 *  and what it carries besides (both pages' answers have them), unused here as on the old page. */
export interface ReportShape {
  ok: boolean;
  name: string;
  missing?: string[];
  tools?: CheckTool[];
  connector?: string;
  mode?: string;
  problem?: string;
  tried?: boolean;
}

/** A check's box: asking, the report, or why it could not run. */
export type CheckState =
  | { kind: "busy"; name: string }
  | { kind: "done"; report: ReportShape }
  | { kind: "error"; message: string };

export function CheckOutput({ state }: { state: CheckState }) {
  const { t } = useMonitor();
  if (state.kind === "busy") {
    return (
      <div className="check">
        <span className="typing"><i /><i /><i /></span> {fill(t.checking, { name: state.name })}
      </div>
    );
  }
  if (state.kind === "error") {
    return <div className="check bad"><b>{state.message}</b></div>;
  }
  return <CheckReport report={state.report} />;
}

export function CheckReport({ report }: { report: ReportShape }) {
  const { t } = useMonitor();
  const tools = report.tools || [];
  const first = tools.find((r) => r.ok && r.sample);
  const failed = tools.filter((r) => r.ok === false).length;
  const head = report.ok ? fill(t.checkOk, { name: report.name })
    : failed ? fill(t.checkBad, { n: failed }) : "";
  return (
    <div className={report.ok ? "check good" : "check bad"}>
      {head && <b>{head}</b>}
      {report.missing && <p className="bad-text">{fill(t.keysMissing, { vars: report.missing.join(", ") })}</p>}
      {tools.length > 0 && (
        <ul className="check-list">
          {tools.map((r, i) => <ToolRow key={i} r={r} />)}
        </ul>
      )}
      {first && <SampleTable sample={first.sample} />}
    </div>
  );
}

/** One question of the check: skipped (it changes data, or there is no data for it), answered, or failed. */
function ToolRow({ r }: { r: CheckTool }) {
  const { t, f } = useMonitor();
  if (r.write) {
    return (
      <li className="muted">
        <Icon name="shield" className="i sm" /><code>{r.tool}</code> <span>{t.writeSkipped}</span>
      </li>
    );
  }
  const brand = r.brand ? <> <span className="mini">{r.brand}</span></> : null;
  if (r.unavailable) {
    return (
      <li className="muted" title={r.error || ""}>
        <Icon name="right" className="i sm" /><code>{r.tool}</code>{brand} <span>{t.shUnavailable}</span>
      </li>
    );
  }
  if (r.probe && r.ok !== false) {
    return (
      <li className={r.ok ? "ok-text" : "muted"}>
        <Icon name={r.ok ? "check" : "right"} className="i sm" /><code>{r.tool}</code> <span>{r.note || ""}</span>
      </li>
    );
  }
  const rows = r.rows !== null && r.rows !== undefined ? `${fill(t.rowsN, { n: r.rows })} · ` : "";
  return (
    <li className={r.ok ? "ok-text" : "bad-text"}>
      <Icon name={r.ok ? "check" : "alert"} className="i sm" /><code>{r.tool || r.capability}</code>{brand}{" "}
      {r.ok ? (
        <>
          <span>
            {rows}
            {f.dur(r.seconds || 0)}
            {r.demo && <> <span className="mini demo">{t.demo}</span></>}
          </span>
          {r.note && <small className="check-note">{r.note}</small>}
        </>
      ) : (
        <span>{r.error || ""}</span>
      )}
    </li>
  );
}

type Row = Record<string, unknown>;

/** The rows to show of an answer: its first list of rows (objects; a list of lists gives index columns, as before),
 *  the columns of the first row that are not themselves lists or objects (6 at most), 3 rows. Null when there is none.
 *  A list whose first row is null is passed over (the old page threw on it and showed the error instead). */
export function sampleRows(sample: unknown): { cols: string[]; rows: unknown[] } | null {
  if (!sample || typeof sample !== "object") return null;
  const list = Object.values(sample as Row).find(
    (v): v is unknown[] => Array.isArray(v) && v.length > 0 && typeof v[0] === "object" && v[0] !== null,
  );
  if (!list) return null;
  const head = list[0] as Row;
  const cols = Object.keys(head).filter((k) => typeof head[k] !== "object" || head[k] === null).slice(0, 6);
  return { cols, rows: list.slice(0, 3) };
}

/** A cell as the old page printed it (String(), nothing for null); a missing row (null) gives empty cells. */
function cell(row: unknown, col: string): string {
  const value = row === null || row === undefined ? undefined : (row as Row)[col];
  return value === null || value === undefined ? "" : String(value);
}

export function SampleTable({ sample }: { sample: unknown }) {
  const found = sampleRows(sample);
  if (!found) return null;
  return (
    <div className="scroll-x">
      <table className="table mini-table">
        <thead>
          <tr>{found.cols.map((c) => <th key={c}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {found.rows.map((row, i) => (
            <tr key={i}>{found.cols.map((c) => <td key={c}>{cell(row, c)}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
