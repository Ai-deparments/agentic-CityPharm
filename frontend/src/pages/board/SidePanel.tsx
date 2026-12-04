/* The board's side: whom to ask and what, then the question's run as it happens (status, time, AI steps, cost, and
   every step on a timeline whose details open on a click), then the answer. */
import { useEffect, useRef, type CSSProperties, type FormEvent, type KeyboardEvent, type RefObject } from "react";
import { fill } from "../../lib/i18n";
import { who, type Org } from "./names";
import { blocks, bold, type Line, type Run } from "./run";
import type { BoardTexts } from "./texts";

interface AskProps {
  t: BoardTexts;
  org: Org;
  target: string;
  question: string;
  working: string;                     // the button's word while a question runs ("" when none does)
  canReplay: boolean;
  notice: string;
  box: RefObject<HTMLTextAreaElement | null>;
  onTarget: (id: string) => void;
  onQuestion: (text: string) => void;
  onAsk: () => void;
  onReplay: () => void;
}

export function AskForm({ t, org, target, question, working, canReplay, notice, box, onTarget, onQuestion, onAsk, onReplay }: AskProps) {
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onAsk();
  };
  const keys = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      onAsk();
    }
  };
  const example = (text: string) => {
    onQuestion(text);
    box.current?.focus();
  };
  return (
    <form id="ask" className="card" onSubmit={submit}>
      <label htmlFor="agent">{t.askTo}</label>
      <select id="agent" value={target} onChange={(e) => onTarget(e.target.value)}>
        {org.departments.map((d) => (
          <optgroup key={d.id} label={d.name}>
            {d.agents.map((id) => <option key={id} value={id}>{who(org, id)}</option>)}
          </optgroup>
        ))}
      </select>
      <textarea id="question" ref={box} rows={3} placeholder={t.placeholder} value={question}
                onChange={(e) => onQuestion(e.target.value)} onKeyDown={keys} />
      <div className="examples">
        {t.examples.map((text) => <button key={text} type="button" onClick={() => example(text)}>{text}</button>)}
      </div>
      <div className="row">
        <button className="primary" type="submit" disabled={Boolean(working)}>{working || t.ask}</button>
        {canReplay && <button className="ghost" type="button" onClick={onReplay}>{t.replay}</button>}
      </div>
      {notice && <p className="notice" role="alert">{notice}</p>}
    </form>
  );
}

function seconds(s: number): string {
  return s < 60 ? `${s.toFixed(1)} s` : `${Math.floor(s / 60)} m ${Math.round(s % 60)} s`;
}

export function RunPanel({ t, org, run, elapsed }: { t: BoardTexts; org: Org; run: Run; elapsed: number }) {
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    if (list.current) list.current.scrollTop = list.current.scrollHeight;     // the newest step in view
  }, [run.lines.length]);
  const name = (id: string | number) => who(org, String(id));
  const status = !run.status ? ""
    : run.status.key === "problem" ? fill(t.problem, { m: run.status.message })
    : fill(t[run.status.key], { a: name(run.status.agent) });
  return (
    <section id="run" className="card">
      <div className="stats">
        <span id="st-status">{status}</span>
        <span>{seconds(elapsed)}</span>
        <span>{fill(t.steps, { n: run.steps })}</span>
        <span>{org.provider === "claude-code" ? t.sub : `$${run.cost.toFixed(4)}`}</span>
      </div>
      <ol id="timeline" ref={list}>
        {run.lines.map((line, i) => <TimelineLine key={i} t={t} line={line} name={name} />)}
      </ol>
    </section>
  );
}

function TimelineLine({ t, line, name }: { t: BoardTexts; line: Line; name: (id: string | number) => string }) {
  const said = "raw" in line.text ? line.text.raw : fill(t[line.text.key], {
    ...line.text.vars,
    ...("a" in line.text.vars ? { a: name(line.text.vars.a) } : {}),
    ...("b" in line.text.vars ? { b: name(line.text.vars.b) } : {}),
  });
  const head = <><span className={line.tone}>{line.sign}</span> {said}</>;
  return (
    <li>
      <span className="t">+{line.t.toFixed(1)}s</span>
      <span className="x" style={{ "--d": line.depth } as CSSProperties}>
        {line.details.length ? (
          <details>
            <summary>{head}</summary>
            {line.details.map((d, i) => (
              <pre key={i}>{d.label && <><b>{t[d.label]}</b>{"\n"}</>}{d.value}</pre>
            ))}
          </details>
        ) : head}
      </span>
    </li>
  );
}

export function Answer({ t, text }: { t: BoardTexts; text: string }) {
  const inline = (s: string) => bold(s).map((part, i) => (typeof part === "string" ? part : <b key={i}>{part.bold}</b>));
  return (
    <section id="answer" className="card answer">
      <h3>{t.answer}</h3>
      <div id="answer-body">
        {blocks(text).map((block, i) => block.list
          ? <ul key={i}>{block.items.map((item, j) => <li key={j}>{inline(item)}</li>)}</ul>
          : <p key={i}>{inline(block.text)}</p>)}
      </div>
    </section>
  );
}
