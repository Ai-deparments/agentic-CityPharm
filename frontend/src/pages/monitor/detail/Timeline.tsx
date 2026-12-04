/* "How it was answered" (monitor.js timeline): who asked, each delegation and its report, each tool call and the other
   audit events of the run tree, each answer, and how it ended — in time order (ties keep this order), each row at its
   run's depth, its time as the offset from the question. Fewer than two rows: nothing to show (no accordion).
   Unlike the old page, an audit row the server had no time for ("at": null) no longer breaks the whole panel ("Invalid
   time value"): it shows "—" and keeps its place after the row before it. */
import type { ReactNode } from "react";
import { fill } from "../../../lib/i18n";
import { vars } from "../bits";
import { APP_COLOUR, fmtDur, hue, pretty, type Format } from "../format";
import type { MonitorTexts } from "../texts";
import type { Meta } from "../types";
import type { moreTexts } from "./moreTexts";
import type { DetailItem } from "./types";

export interface Row {
  key: string;
  at: number;                               // ms; NaN when the server had no time for it
  d: number;                                // depth (a delegation sits one level above its run's events)
  cls?: "ok" | "bad" | "warn";
  c?: string;                               // the dot's colour
  body: ReactNode;
  more?: ReactNode;                         // opens under the row (a task, a tool's input, a message)
}

interface Words {
  t: MonitorTexts;
  more: (typeof moreTexts)["en"];
  f: Format;
  meta: Meta | null;
  now: number;
}

/** A value of an audit row's detail as text ("" for nothing), the way the old page's `x || "?"` read it. */
function text(value: unknown): string {
  return value ? String(value) : "";
}

export function timelineRows(item: DetailItem, { t, more, f, meta, now }: Words): Row[] {
  const t0 = Date.parse(item.at);
  const runs = item.runs ?? [];
  const byId = new Map(runs.map((r) => [r.id, r]));
  const depth = (id: number) => {
    let d = 0;
    let r = byId.get(id);
    while (r && r.parent && d <= runs.length) {             // (a loop in the parents would never end)
      d += 1;
      r = byId.get(r.parent);
    }
    return d;
  };
  const entry = item.chain?.[0] || item.agent;
  const rows: Row[] = [];
  const person = item.person;
  rows.push({ key: "asked", at: t0, d: 0, c: person.kind === "app" ? APP_COLOUR : hue(person.name),   // its avatar's
    body: fill(t.tlAsked, { p: person.name, a: f.agentName(item.agent) }) });
  if (item.status === "refused") rows.push({ key: "refused", at: t0, d: 0, cls: "warn", body: t.tlRefused });
  for (const r of runs) {
    if (r.kind !== "delegation") continue;
    const parent = r.parent !== null ? byId.get(r.parent) : undefined;
    const started = Date.parse(r.started);
    rows.push({ key: `run${r.id}`, at: started, d: depth(r.id) - 1, c: f.deptColor(r.agent),
      body: fill(t.tlDelegated, { a: f.agentName(parent ? parent.agent : entry), b: f.agentName(r.agent) }),
      more: r.task ? <div className="task">{r.task}</div> : undefined });
    if (r.finished) {
      const finished = Date.parse(r.finished);
      rows.push({ key: `run${r.id}end`, at: finished, d: depth(r.id), cls: r.status === "done" ? "ok" : "bad",
        c: f.deptColor(r.agent),
        body: (
          <>
            {fill(t.tlReported, { a: f.agentName(r.agent) })}{" "}
            <span className="muted">{`· ${fmtDur((finished - started) / 1000)}`}</span>
            {r.status !== "done" ? <>{" "}<span className="mini err">{more.states[r.status] || r.status}</span></> : null}
          </>
        ) });
    }
  }
  (item.events ?? []).forEach((e, i) => {
    const run = e.run !== null ? byId.get(e.run) : undefined;
    const d = run ? depth(run.id) : 0;
    const at = Date.parse(e.at ?? "");
    const c = e.agent ? f.deptColor(e.agent) : undefined;   // a row without an agent: "?", not "null"
    const a = e.agent ? f.agentName(e.agent) : "?";
    const det = e.detail ?? {};
    const key = `ev${e.id ?? `@${i}`}`;
    switch (e.kind) {
      case "tool": {
        const name = e.name || "";
        if (name === "delegate" || name === "report") return;     // drawn from the runs
        const cap = name.includes("__") ? name.split("__")[0] : null;
        const real = Boolean(cap && meta?.systems[cap]);
        const badge = e.error ? <span className="mini err">{fill(t.errors, { n: 1 })}</span>
          : e.demo ? <span className="mini demo">{t.demo}</span>
          : real ? <span className="mini real">{t.real}</span> : null;
        rows.push({ key, at, d, c, cls: e.error ? "bad" : undefined,
          body: <>{fill(t.tlTool, { a, tool: f.toolLabel(name) })}{badge}</>,
          more: e.input && e.input !== "{}" ? <pre>{pretty(e.input)}</pre> : undefined });
        return;
      }
      case "sources": {
        const list = det.sources;
        rows.push({ key, at, d, c,
          body: <>{t.tlDocs}: <span className="muted">{Array.isArray(list) ? list.join(", ") : text(list)}</span></> });
        return;
      }
      case "delegate_denied":
        rows.push({ key, at, d, cls: "bad", body: fill(t.tlDenied, { a, to: f.agentName(text(det.to) || "?") }) });
        return;
      case "notify_denied":
        rows.push({ key, at, d, cls: "bad", body: fill(t.tlDenied, { a, to: text(det.to) || "?" }) });
        return;
      case "approval_requested":
        rows.push({ key, at, d, cls: "warn", body: fill(t.tlApproval, { a, who: text(det.approver) || "?",
          tool: f.toolLabel(text(det.tool).replace(":", "__")) }) });
        return;
      case "notify":
        rows.push({ key, at, d, c, body: fill(t.tlNotify, { a, to: text(det.to) || "?" }),
          more: det.text ? <div className="task">{String(det.text)}</div> : undefined });
        return;
      case "report":
        rows.push({ key, at, d, c, body: fill(t.tlReport, { a }),
          more: det.text ? <div className="task">{String(det.text)}</div> : undefined });
        return;
      case "budget_stop":
        rows.push({ key, at, d, cls: "bad", body: t.tlBudget });
        return;
      case "cut_off":
        rows.push({ key, at, d, cls: "warn", body: t.tlCut });
        return;
      case "connector_error":
        rows.push({ key, at, d, cls: "bad", body: <>{t.tlConnector}: <span className="muted">{text(det.error)}</span></> });
        return;
      default:                                                     // answer_corrected, context_error, …: not drawn
    }
  });
  for (const ans of item.answers ?? []) {
    rows.push({ key: `ans${ans.id}`, at: Date.parse(ans.at), d: 0, cls: "ok", body: fill(t.tlAnswered, { a: f.agentName(entry) }) });
  }
  if (item.status === "failed") {
    const known = rows.map((r) => r.at).filter(Number.isFinite);
    rows.push({ key: "failed", at: known.length ? Math.max(...known) : t0, d: 0, cls: "bad",
      body: fill(t.tlFailed, { e: f.failReason(item) }) });
  }
  if (item.status === "answering") rows.push({ key: "working", at: now, d: 0, body: <span className="muted">{t.tlWorking}</span> });
  if (rows.length < 2) return [];
  let last = t0;                                                   // a row without a time sorts as the one before it
  const keyed = rows.map((r, i) => {
    if (Number.isFinite(r.at)) last = r.at;
    return { r, i, at: last };
  });
  return keyed.sort((x, y) => (x.at - y.at) || (x.i - y.i)).map((x) => x.r);
}

export function Timeline({ rows, t0, f }: { rows: Row[]; t0: number; f: Format }) {
  return (
    <ol className="tl">
      {rows.map((r) => {
        const known = Number.isFinite(r.at);
        return (
          <li key={r.key}>
            <span className="t" title={known ? f.full(new Date(r.at).toISOString()) : undefined}>
              {known ? `+${fmtDur(Math.max(0, (r.at - t0) / 1000))}` : "—"}
            </span>
            <div className={r.cls ? `x ${r.cls}` : "x"} style={vars({ d: Math.max(0, r.d), c: r.c })}>
              {r.more ? <details><summary>{r.body}</summary>{r.more}</details> : r.body}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
