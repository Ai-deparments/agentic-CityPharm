/* A wizard step in a drawer: what the wizard says, and a form for what it asks — yes or no, one of a list, a text, a
   secret (never sent back to the page), or which departments to switch on and off. The step runs on the server; this
   follows its events (and catches up after a dropped connection), answers, and can stop it. */
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Linkify } from "../../components/Linkify";
import { ApiError, heldKey, postJson } from "../../lib/api";
import { fill } from "../../lib/i18n";
import { qrPath } from "./qr";
import type { SetupKey, SetupTexts } from "./texts";
import { answerText, deptChanges, newWizard, step, type Line, type Wizard, type WizardEvent } from "./wizard";

const TITLES: Record<string, SetupKey> = { new: "aNew", key: "aKey", company: "aCompany", org: "aOrg", telegram: "aTelegram",
                                           fronts: "aFronts", connect: "aConnect", start: "aStart" };
const ICONS: Record<string, string> = { good: "✓", warn: "!", bad: "✗" };
const RETRY_MS = 1500;

interface Props {
  t: SetupTexts;
  id: string;
  action: string;
  onClose: () => void;
  onEnded: () => void;
  toast: (text: string, kind?: "ok" | "bad") => void;
}

export function WizardDrawer({ t, id, action, onClose, onEnded, toast }: Props) {
  const [wizard, setWizard] = useState<Wizard>(() => newWizard(id, action));
  const [replying, setReplying] = useState(false);
  const [stopping, setStopping] = useState(false);
  const seen = useRef(0);
  const ended = useRef(false);
  const log = useRef<HTMLDivElement>(null);

  useEffect(() => {                                              // the step's events, from the last one seen
    let source: EventSource | null = null;
    let retry = 0;
    let open = true;
    const listen = () => {
      const key = heldKey();
      source = new EventSource(`/api/setup/events?session=${encodeURIComponent(id)}&from=${seen.current}`
                               + (key ? `&t=${encodeURIComponent(key)}` : ""));
      source.onmessage = (message) => {
        const ev = JSON.parse(message.data) as WizardEvent;
        if (ev.n <= seen.current) return;
        seen.current = ev.n;
        setWizard((w) => step(w, ev));
        if (ev.kind === "answer") setReplying(false);
        if (ev.kind === "end") {
          ended.current = true;
          source?.close();
          onEnded();
        }
      };
      source.onerror = () => {
        source?.close();
        if (open && !ended.current) retry = window.setTimeout(listen, RETRY_MS);
      };
    };
    listen();
    return () => {
      open = false;
      window.clearTimeout(retry);
      source?.close();
    };
  }, [id, onEnded]);

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [wizard.log.length]);

  useEffect(() => {                                              // the page under the drawer stays still
    document.body.classList.add("drawer-open");
    const keys = (e: KeyboardEvent) => {
      if (e.key === "Escape" && ended.current) onClose();
    };
    document.addEventListener("keydown", keys);
    return () => {
      document.body.classList.remove("drawer-open");
      document.removeEventListener("keydown", keys);
    };
  }, [onClose]);

  async function reply(value: unknown) {
    const asked = wizard.pending;
    if (!asked) return;
    setReplying(true);
    try {
      await postJson("/api/setup/answer", { session: id, n: asked.n, value });
    } catch (err) {
      toast((err as Error).message, "bad");
      setReplying(false);
    }
  }

  async function stop() {
    if (wizard.ended) return onClose();
    setStopping(true);
    try {
      await postJson("/api/setup/cancel", { session: id });
    } catch (err) {
      toast((err as ApiError).message, "bad");
      setStopping(false);
    }
  }

  const done = wizard.ended;
  return (
    <>
      <div className="backdrop" />
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="d-title">
        <header>
          <h2 id="d-title">{t[TITLES[action] ?? "aStart"]}</h2>
          <button className="ghost" type="button" disabled={stopping && !done} onClick={done ? onClose : stop}>
            {done ? t.dClose : stopping ? t.stopping : t.stopStep}
          </button>
        </header>
        <div className="d-log" ref={log}>
          {wizard.log.map((line) => <LogLine key={line.n} line={line} t={t} wizard={wizard} toast={toast} />)}
        </div>
        <div className="d-form">
          {done ? <Ended t={t} state={done.state} error={done.error} onClose={onClose} />
            : wizard.pending && !replying ? <Question key={wizard.pending.n} t={t} ev={wizard.pending} wizard={wizard} reply={reply} />
              : <p className="muted waiting">{t.working}</p>}
        </div>
      </aside>
    </>
  );
}

function LogLine({ line, t, wizard, toast }: { line: Line; t: SetupTexts; wizard: Wizard; toast: Props["toast"] }) {
  switch (line.kind) {
    case "step":
      return <h3 className="ev-step">{line.step ? <span>{line.step}/{line.total}</span> : null}{line.text}</h3>;
    case "quote":
      return <p className="ev-quote"><Linkify text={line.text} /></p>;
    case "question":
      return <p className="ev q"><span><Linkify text={line.text} /></span></p>;
    case "qr": {
      const { size, d } = qrPath(line.rows);
      const copy = async () => {
        try {
          await navigator.clipboard.writeText(line.url);
          toast(t.copied, "ok");
        } catch {
          toast(line.url);                                     // no clipboard here: shown to copy by hand
        }
      };
      return (
        <div className="ev-qr">
          <div className="code">
            <svg xmlns="http://www.w3.org/2000/svg" viewBox={`0 0 ${size} ${size}`} shapeRendering="crispEdges" role="img" aria-label="QR">
              <rect width={size} height={size} fill="#fff" />
              <path d={d} fill="#000" />
            </svg>
          </div>
          <div className="side">
            <p>{line.label}</p>
            <p className="mono small"><Linkify text={line.url} /></p>
            <button type="button" className="ghost small" onClick={copy}>{t.copyLink}</button>
          </div>
        </div>
      );
    }
    case "you": {
      const words = { yes: t.yes, no: t.no, hidden: t.hidden, leftEmpty: t.leftEmpty, on: t.on, off: t.off, done: t.done };
      return (
        <p className={line.answer.secret ? "ev you secret" : "ev you"}>
          <span>{answerText(line.asked, line.answer, wizard.depts?.rows ?? [], words)}</span>
        </p>
      );
    }
    default:
      return (
        <p className={`ev ${line.kind}`}>
          {ICONS[line.kind] && <i>{ICONS[line.kind]}</i>}
          <span><Linkify text={line.text} /></span>
        </p>
      );
  }
}

function Question({ t, ev, wizard, reply }: { t: SetupTexts; ev: WizardEvent; wizard: Wizard; reply: (v: unknown) => void }) {
  const [value, setValue] = useState(ev.kind === "secret" ? "" : String(ev.default ?? ""));
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ev.kind !== "secret") input.current?.select();
  }, [ev.kind]);

  if (ev.kind === "yes") {
    return (
      <div className="row end">
        <button type="button" className={ev.default ? "ghost" : "primary"} autoFocus={!ev.default} onClick={() => reply(false)}>{t.no}</button>
        <button type="button" className={ev.default ? "primary" : "ghost"} autoFocus={Boolean(ev.default)} onClick={() => reply(true)}>{t.yes}</button>
      </div>
    );
  }
  if (ev.kind === "choose") {
    return (
      <div className="options">
        {(ev.options ?? []).map((option, i) => (
          <button key={i} type="button" className={ev.default === i + 1 ? "option def" : "option"} onClick={() => reply(i + 1)}>
            <span className="num">{i + 1}</span>{option}
          </button>
        ))}
        {ev.zero && <button type="button" className="ghost" onClick={() => reply(0)}>{ev.zero}</button>}
      </div>
    );
  }
  if (ev.kind === "ask" && ev.key === "org.edit" && wizard.depts) {
    const rows = wizard.depts.rows;
    return (
      <>
        <p className="q-label">{ev.label}</p>
        <ul className="toggles">
          {rows.map((r) => (
            <li key={r.n}>
              <label>
                <input type="checkbox" checked={r.n in checked ? checked[r.n] : r.on}
                       onChange={(e) => setChecked((c) => ({ ...c, [r.n]: e.target.checked }))} />
                <b>{r.name}</b>
                <small>{r.tail}</small>
              </label>
            </li>
          ))}
        </ul>
        <p className="muted small">{String(wizard.depts.total ?? "")}</p>
        <div className="row end">
          <button type="button" className="ghost" onClick={() => reply("")}>{t.done}</button>
          <button type="button" className="primary" onClick={() => reply(deptChanges(rows, checked))}>{t.apply}</button>
        </div>
      </>
    );
  }
  const secret = ev.kind === "secret";
  const empty = secret ? (ev.key === "key.keep" ? t.keepIt : t.later) : !ev.required && !ev.default ? t.skip : "";
  const submit = (e: FormEvent) => {
    e.preventDefault();
    reply(value);
  };
  return (
    <form onSubmit={submit} autoComplete="off">
      <div className="row">
        <input ref={input} type={secret ? "password" : "text"} aria-label={ev.label} spellCheck={false} autoFocus
               autoComplete={secret ? "new-password" : "off"} value={value} onChange={(e) => setValue(e.target.value)} />
        <button type="submit" className="primary">{secret ? t.save : t.ok}</button>
      </div>
      {empty && <div className="row end"><button type="button" className="ghost small" onClick={() => reply("")}>{empty}</button></div>}
    </form>
  );
}

function Ended({ t, state, error, onClose }: { t: SetupTexts; state: string; error: string; onClose: () => void }) {
  const message = state === "done" ? t.stepDone : state === "stopped" ? t.stepStopped : fill(t.stepFailed, { e: error || "?" });
  return (
    <>
      <p className={`end ${state}`}>{message}</p>
      <div className="row end"><button type="button" className="primary" autoFocus onClick={onClose}>{t.dClose}</button></div>
    </>
  );
}
