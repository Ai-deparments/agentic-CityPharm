import { describe, expect, it } from "vitest";
import { qrPath } from "./qr";
import { answerText, deptChanges, newWizard, step, type WizardEvent } from "./wizard";

const WORDS = { yes: "Yes", no: "No", hidden: "•• (hidden)", leftEmpty: "(left empty)", on: "on", off: "off", done: "Done" };
const play = (events: WizardEvent[]) => events.reduce(step, newWizard("s1", "org"));

describe("a wizard step, event by event", () => {
  const events: WizardEvent[] = [
    { n: 1, kind: "step", text: "Departments", step: 3, total: 8 },
    { n: 2, kind: "line", text: "   " },
    { n: 3, kind: "line", text: "│ Sotuv: 4 agents" },
    { n: 4, kind: "departments", label: "Your departments", total: "2 of 3 on",
      rows: [{ n: 1, name: "Sales", tail: "4 agents", on: true }, { n: 2, name: "Finance", tail: "3", on: false },
             { n: 3, name: "HR", tail: "2", on: true }] },
    { n: 5, kind: "ask", key: "org.edit", label: "Which departments?", default: "" },
  ];

  it("shows what the wizard says and asks — blank lines dropped, quoted blocks as quotes", () => {
    const w = play(events);
    expect(w.log.map((l) => [l.kind, "text" in l ? l.text : ""])).toEqual([
      ["step", "Departments"], ["quote", "Sotuv: 4 agents"], ["good", "2 of 3 on"],
    ]);
    expect(w.pending?.n).toBe(5);                              // the department list asks with its own form, no bubble
    expect(w.depts?.rows).toHaveLength(3);
  });

  it("takes an answer once, reads it back in words, and takes nothing after the end", () => {
    let w = play([...events, { n: 6, kind: "answer", to: 5, value: "+2 -3" }]);
    expect(w.pending).toBeNull();
    const you = w.log[w.log.length - 1];
    expect(you.kind === "you" && answerText(you.asked, you.answer, w.depts!.rows, WORDS)).toBe("Finance on · HR off");
    expect(step(w, { n: 6, kind: "line", text: "again" })).toBe(w);             // seen already (a reconnect)
    w = step(w, { n: 7, kind: "end", state: "done" });
    expect(w.ended).toEqual({ state: "done", error: "" });
    expect(step(w, { n: 8, kind: "line", text: "late" })).toBe(w);
  });

  it("reads every kind of answer back without ever showing a secret", () => {
    const asked = (kind: string, more: Partial<WizardEvent> = {}): WizardEvent => ({ n: 1, kind, ...more });
    const answer = (value: unknown, more: Partial<WizardEvent> = {}): WizardEvent => ({ n: 2, kind: "answer", to: 1, value, ...more });
    expect(answerText(asked("secret"), answer(null, { secret: true }), [], WORDS)).toBe("•• (hidden)");
    expect(answerText(asked("secret"), answer(null, { secret: true, empty: true }), [], WORDS)).toBe("(left empty)");
    expect(answerText(asked("yes"), answer(true), [], WORDS)).toBe("Yes");
    expect(answerText(asked("choose", { options: ["Anthropic API", "Subscription"], zero: "Back" }), answer(2), [], WORDS)).toBe("Subscription");
    expect(answerText(asked("choose", { options: ["a"], zero: "Back" }), answer(0), [], WORDS)).toBe("Back");
    expect(answerText(asked("ask"), answer(""), [], WORDS)).toBe("(left empty)");
    expect(answerText(asked("ask", { key: "org.edit" }), answer(""), [], WORDS)).toBe("Done");
  });

  it("sends only the departments switched, as the wizard reads them", () => {
    const rows = [{ n: 1, name: "Sales", tail: "", on: true }, { n: 2, name: "Finance", tail: "", on: false }];
    expect(deptChanges(rows, {})).toBe("");
    expect(deptChanges(rows, { 1: false, 2: true })).toBe("-1 +2");
    expect(deptChanges(rows, { 1: true })).toBe("");
  });
});

describe("the QR code", () => {
  it("draws each run of dark modules as one rectangle, inside a quiet zone of 4", () => {
    const { size, d } = qrPath(["110", "011"]);
    expect(size).toBe(2 + 8);
    expect(d).toBe("M4 4h2v1h-2zM5 5h2v1h-2z");
  });
});
