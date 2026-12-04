/* A check of a spreadsheet: the real `sheets` connector asked the agents' questions (monitor.js sheetCheck,
   checkReport, sampleTable — the last two are shared with the Connections page and drawn here the same way). */
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { useMonitor } from "../context";
import { Busy, SheetFacts, SheetProblems } from "./parts";
import type { CheckReportData, CheckTool, SheetCheck, SheetKind } from "./types";

/** What a check shows while it runs, when it answered, or why it failed. */
export type CheckState =
  | { state: "running" }
  | { state: "done"; res: SheetCheck }
  | { state: "failed"; message: string };

export function CheckOut({ check, kind }: { check: CheckState; kind: Pick<SheetKind, "fields"> }) {
  const { t } = useMonitor();
  if (check.state === "running") return <div className="check"><Busy text={t.shChecking} /></div>;
  if (check.state === "failed") return <div className="check bad"><b>{check.message}</b></div>;
  const { summary, report } = check.res;
  return (
    <>
      {summary ? <p className="note sheet-sum"><SheetFacts s={summary} withFile={false} /></p> : null}
      <SheetProblems kind={kind} s={summary} />
      {report ? <CheckReport report={report} /> : null}
    </>
  );
}

function ToolRow({ r }: { r: CheckTool }) {
  const { t, f } = useMonitor();
  if (r.write) {
    return <li className="muted"><Icon name="shield" className="i sm" /><code>{r.tool}</code>{" "}<span>{t.writeSkipped}</span></li>;
  }
  if (r.unavailable) {
    return (
      <li className="muted" title={r.error || ""}>
        <Icon name="right" className="i sm" /><code>{r.tool}</code>{" "}<span>{t.shUnavailable}</span>
      </li>
    );
  }
  if (!r.ok) {
    return <li className="bad-text"><Icon name="alert" className="i sm" /><code>{r.tool || r.capability}</code>{" "}<span>{r.error || ""}</span></li>;
  }
  const rows = r.rows !== null && r.rows !== undefined ? `${fill(t.rowsN, { n: r.rows })} · ` : "";
  return (
    <li className="ok-text">
      <Icon name="check" className="i sm" /><code>{r.tool || r.capability}</code>{" "}
      <span>{rows}{f.dur(r.seconds || 0)}{r.demo ? <>{" "}<span className="mini demo">{t.demo}</span></> : null}</span>
      {r.note ? <small className="check-note">{r.note}</small> : null}
    </li>
  );
}

/** The report of `agentco check --json`: a heading, the missing keys, one row per question, a few rows of real data. */
export function CheckReport({ report }: { report: CheckReportData }) {
  const { t } = useMonitor();
  const tools = report.tools || [];
  const first = tools.find((r) => r.ok && r.sample);
  const failed = tools.filter((r) => r.ok === false).length;
  const head = report.ok ? fill(t.checkOk, { name: report.name }) : failed ? fill(t.checkBad, { n: failed }) : "";
  return (
    <div className={report.ok ? "check good" : "check bad"}>
      {head ? <b>{head}</b> : null}
      {report.missing ? <p className="bad-text">{fill(t.keysMissing, { vars: report.missing.join(", ") })}</p> : null}
      {tools.length ? <ul className="check-list">{tools.map((r, i) => <ToolRow key={i} r={r} />)}</ul> : null}
      {first ? <SampleTable sample={first.sample} /> : null}
    </div>
  );
}

function cell(row: unknown, col: string): string {
  const value = row && typeof row === "object" ? (row as Record<string, unknown>)[col] : undefined;
  return value === null || value === undefined ? "" : String(value);
}

/** The first list of records in an answer: up to 6 plain columns, 3 rows. */
export function SampleTable({ sample }: { sample: unknown }) {
  const list = sample && typeof sample === "object"
    ? (Object.values(sample as object).find((v) => Array.isArray(v) && v.length > 0 && typeof v[0] === "object" && v[0] !== null) as
      Record<string, unknown>[] | undefined)
    : undefined;
  if (!list) return null;
  const cols = Object.keys(list[0]).filter((k) => typeof list[0][k] !== "object" || list[0][k] === null).slice(0, 6);
  return (
    <div className="scroll-x">
      <table className="table mini-table">
        <thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>{list.slice(0, 3).map((row, i) => <tr key={i}>{cols.map((c) => <td key={c}>{cell(row, c)}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}
