import { describe, expect, it } from "vitest";
import { blocks, bold, newRun, step, type Run, type RunEvent } from "./run";

const DELEGATED: RunEvent[] = [
  { kind: "ready", t: 0 },
  { kind: "turn_start", t: 0.1, agent: "leadership.coo", depth: 0, task: "Bugun qancha sotdik?" },
  { kind: "llm_start", t: 0.2, agent: "leadership.coo" },
  { kind: "llm_end", t: 1.0, agent: "leadership.coo", cost: 0.002 },
  { kind: "tool_call", t: 1.1, agent: "leadership.coo", name: "delegate", input: "{}" },
  { kind: "turn_start", t: 1.2, agent: "bi.bi", depth: 1, task: "Savdo hisoboti" },
  { kind: "llm_start", t: 1.3, agent: "bi.bi" },
  { kind: "tool_call", t: 2.0, agent: "bi.bi", depth: 1, name: "pos__sales_summary", input: '{"date": "2026-10-05"}', result: "12,4 mln" },
  { kind: "turn_end", t: 3.4, agent: "bi.bi", depth: 1, text: "12,4 mln so'm" },
  { kind: "turn_end", t: 4.0, agent: "leadership.coo", depth: 0 },
  { kind: "done", t: 4.1, agent: "leadership.coo", answer: "Bugun 12,4 mln so'm", cost: 0.0042 },
];

const play = (events: RunEvent[], from: Run = newRun("leadership.coo")) => events.reduce(step, from);

describe("a question's run, event by event", () => {
  it("follows a delegation: who waits, who thinks, the wire between them, the timeline, the answer", () => {
    const mid = play(DELEGATED.slice(0, 7));
    expect(mid.stack.map((s) => s.id)).toEqual(["leadership.coo", "bi.bi"]);
    expect(mid.marks).toEqual({ "leadership.coo": "waiting", "bi.bi": "thinking" });
    expect(mid.wires).toEqual([{ from: "leadership.coo", to: "bi.bi", state: "active" }]);
    expect(mid.status).toEqual({ key: "thinking", agent: "bi.bi" });
    expect(mid.steps).toBe(2);
    expect(mid.cost).toBeCloseTo(0.002);

    const end = play(DELEGATED);
    expect(end.finished && end.answer).toBe("Bugun 12,4 mln so'm");
    expect(end.cost).toBe(0.0042);                                  // the engine's own total at the end
    expect(end.wires).toEqual([{ from: "leadership.coo", to: "bi.bi", state: "done" }]);
    expect(end.marks).toEqual({ "leadership.coo": "done", "bi.bi": "done" });
    expect(end.status).toEqual({ key: "done", agent: "leadership.coo" });
    expect(end.lines.map((l) => [l.sign, "key" in l.text ? l.text.key : l.text.raw])).toEqual([
      ["▶", "received"], ["→", "asked"], ["·", "used"], ["✓", "answered"], ["✔", "done"],
    ]);
    const used = end.lines[2];
    expect(used.text).toEqual({ key: "used", vars: { a: "bi.bi", tool: "pos: sales_summary" } });
    expect(used.details).toEqual([{ label: "input", value: '{"date": "2026-10-05"}' }, { label: "result", value: "12,4 mln" }]);
    expect(end.lines[3].text).toEqual({ key: "answered", vars: { a: "bi.bi", s: 2 } });
  });

  it("marks everyone still working when the run fails, and takes nothing after the end", () => {
    const failed = play([...DELEGATED.slice(0, 7), { kind: "error", t: 2.5, message: "model unavailable" }]);
    expect(failed.marks).toEqual({ "leadership.coo": "error", "bi.bi": "error" });
    expect(failed.status).toEqual({ key: "problem", message: "model unavailable" });
    expect(step(failed, { kind: "llm_start", t: 3, agent: "bi.bi" })).toBe(failed);
  });

  it("shows no line for delegating or reporting: the wires and answers say it", () => {
    const run = play(DELEGATED.slice(0, 5));
    expect(run.lines).toHaveLength(1);
  });
});

describe("the answer as the board shows it", () => {
  it("makes lists of dashes and numbers, ends a list at a blank line, and keeps **bold**", () => {
    expect(blocks("Savdo:\n- un\n- yog'\n\n1. birinchi\nOxiri")).toEqual([
      { list: false, text: "Savdo:" },
      { list: true, items: ["un", "yog'"] },
      { list: true, items: ["birinchi"] },
      { list: false, text: "Oxiri" },
    ]);
    expect(bold("jami **12,4 mln** so'm")).toEqual(["jami ", { bold: "12,4 mln" }, " so'm"]);
  });
});
