/* One question on the board, as the engine reports it (Engine.run's events through /api/events): who got it, who
   asked whom, the tools they used, who answered, the cost. `step` turns one event into the next state — no DOM, no
   timers — so a live run and a replay are the same events, and the tests need no browser. */

export interface RunEvent {
  kind: string;                    // ready, turn_start, llm_start, llm_end, tool_call, turn_end, done, error
  t: number;                       // seconds since the question was asked
  agent?: string;
  depth?: number;
  task?: string;
  text?: string;
  name?: string;
  input?: string;
  result?: string;
  error?: boolean;
  cost?: number;
  answer?: string;
  message?: string;
}

export type Mark = "thinking" | "waiting" | "done" | "error";
export interface Wire { from: string; to: string; state: "active" | "done" }
export interface Detail { label: "" | "input" | "result" | "report"; value: string }
/** A timeline line: what happened (a text key of texts.ts and its parts, agents by id), and its details. */
export interface Line {
  t: number;
  depth: number;
  sign: "→" | "▶" | "·" | "✓" | "✔" | "✗";
  tone: "ac" | "ok" | "bad";
  text: { key: "received" | "asked" | "used" | "answered" | "done"; vars: Record<string, string | number> } | { raw: string };
  details: Detail[];
}
export type Status =
  | { key: "received" | "thinking" | "done"; agent: string }
  | { key: "problem"; message: string };

export interface Run {
  stack: { id: string; t: number }[];   // who is working now, and who is waiting for them below
  steps: number;
  cost: number;
  marks: Record<string, Mark>;           // every agent in the work, with what it is doing (in it at all: "involved")
  wires: Wire[];
  lines: Line[];
  status: Status | null;
  answer: string | null;
  finished: boolean;
}

export function newRun(target: string): Run {
  return { stack: [], steps: 0, cost: 0, marks: {}, wires: [], lines: [], status: { key: "received", agent: target },
           answer: null, finished: false };
}

const details = (...pairs: [Detail["label"], string | undefined][]): Detail[] =>
  pairs.filter(([, value]) => Boolean(value)).map(([label, value]) => ({ label, value: value as string }));

export function step(run: Run, ev: RunEvent): Run {
  if (run.finished) return run;
  const depth = ev.depth || 0;
  const agent = ev.agent || "";
  const next: Run = { ...run, stack: [...run.stack], marks: { ...run.marks }, wires: [...run.wires], lines: [...run.lines] };
  switch (ev.kind) {
    case "turn_start": {
      const parent = next.stack.length ? next.stack[next.stack.length - 1].id : null;
      if (parent) {
        next.marks[parent] = "waiting";
        next.wires.push({ from: parent, to: agent, state: "active" });
        next.lines.push({ t: ev.t, depth: depth - 1, sign: "→", tone: "ac", text: { key: "asked", vars: { a: parent, b: agent } },
                          details: details(["", ev.task]) });
      } else {
        next.lines.push({ t: ev.t, depth: 0, sign: "▶", tone: "ac", text: { key: "received", vars: { a: agent } },
                          details: details(["", ev.task]) });
      }
      next.stack.push({ id: agent, t: ev.t });
      next.marks[agent] = "thinking";
      next.status = { key: "thinking", agent };
      return next;
    }
    case "llm_start":
      next.steps += 1;
      next.marks[agent] = "thinking";
      next.status = { key: "thinking", agent };
      return next;
    case "llm_end":
      next.cost += ev.cost || 0;
      return next;
    case "tool_call": {
      if (ev.name === "delegate" || ev.name === "report" || !ev.name) return run;
      next.lines.push({ t: ev.t, depth, sign: "·", tone: ev.error ? "bad" : "ac",
                        text: { key: "used", vars: { a: agent, tool: ev.name.replace("__", ": ") } },
                        details: details(["input", ev.input], ["result", ev.result]) });
      return next;
    }
    case "turn_end": {
      const top = next.stack.pop();
      const id = top ? top.id : agent;
      next.marks[id] = "done";
      const parent = next.stack[next.stack.length - 1];
      if (parent) {
        next.wires = next.wires.map((w) => (w.from === parent.id && w.to === id && w.state === "active" ? { ...w, state: "done" } : w));
        next.marks[parent.id] = "thinking";
        next.status = { key: "thinking", agent: parent.id };
        next.lines.push({ t: ev.t, depth: depth - 1, sign: "✓", tone: "ok",
                          text: { key: "answered", vars: { a: id, s: Math.max(0, Math.round(ev.t - (top ? top.t : 0))) } },
                          details: details(["report", ev.text]) });
      }
      return next;
    }
    case "done":
      next.finished = true;
      next.status = { key: "done", agent };
      next.answer = ev.answer || "";
      if (typeof ev.cost === "number") next.cost = ev.cost;
      next.lines.push({ t: ev.t, depth: 0, sign: "✔", tone: "ok", text: { key: "done", vars: { a: agent } }, details: [] });
      return next;
    case "error":
      next.finished = true;
      next.status = { key: "problem", message: ev.message || "" };
      next.lines.push({ t: ev.t, depth: 0, sign: "✗", tone: "bad", text: { raw: ev.message || "" }, details: [] });
      for (const s of next.stack) next.marks[s.id] = "error";
      return next;
    default:
      return run;                       // "ready" and anything newer: nothing to show yet
  }
}

/** The answer's lines as the board shows them: paragraphs, and lists from "- …", "• …" or "1. …" lines; **bold**. */
export type Block = { list: false; text: string } | { list: true; items: string[] };

export function blocks(answer: string): Block[] {
  const out: Block[] = [];
  let list: { list: true; items: string[] } | null = null;
  for (const line of answer.split("\n")) {
    const item = line.match(/^\s*(?:[-•*]|\d+[.)])\s+(.*)$/);
    if (item) {
      if (!list) out.push((list = { list: true, items: [] }));
      list.items.push(item[1]);
      continue;
    }
    list = null;                                         // any other line, a blank one too, ends a list
    if (line.trim()) out.push({ list: false, text: line });
  }
  return out;
}

/** "a **b** c" → ["a ", {bold: "b"}, " c"]. */
export function bold(text: string): (string | { bold: string })[] {
  return text.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 === 1 ? { bold: part } : part)).filter((p) => p !== "");
}
