/* What opens under the dashboard: the full check, the log, the first web accounts (the owner's, with a one-time
   password shown once, and the installer's own), each in a card with a close button. */
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Linkify } from "../../components/Linkify";
import { fill } from "../../lib/i18n";
import type { SetupTexts } from "./texts";

export type PanelState =
  | { kind: "doctor"; items?: { ok: boolean; text: string; fix: string }[]; error?: string }
  | { kind: "logs"; text: string }
  | { kind: "accounts"; error?: string; working?: boolean }
  | { kind: "owner"; username: string; password: string; you: string | null };

export interface Accounts { username: string; name: string; password: string; repeat: string }

interface Props {
  t: SetupTexts;
  panel: PanelState;
  onClose: () => void;
  onLogs: () => void;
  onAccounts: (accounts: Accounts | null) => void;      // null: only the owner's
  onDone: () => void;
}

export function Panel({ t, panel, onClose, onLogs, onAccounts, onDone }: Props) {
  const card = useRef<HTMLElement>(null);
  useEffect(() => {
    card.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, [panel.kind]);
  const frame = (title: string, body: ReactNode) => (
    <section className="card extra" ref={card}>
      <header className="card-h">
        <h2>{title}</h2>
        <button type="button" className="ghost" onClick={panel.kind === "owner" ? onDone : onClose}>{t.close}</button>
      </header>
      {body}
    </section>
  );
  switch (panel.kind) {
    case "doctor":
      return frame(t.doctor, <Doctor t={t} panel={panel} />);
    case "logs":
      return frame(t.logs, <Logs t={t} text={panel.text} onRefresh={onLogs} />);
    case "accounts":
      return frame(t.waTitle, <AccountsForm t={t} panel={panel} onAccounts={onAccounts} />);
    case "owner":
      return frame(t.waDoneTitle, (
        <>
          <p className="muted">{t.waDoneLead}</p>
          <dl className="otp">
            <dt>{t.waUserLbl}</dt><dd className="mono">{panel.username}</dd>
            <dt>{t.waOtp}</dt><dd className="mono">{panel.password}</dd>
          </dl>
          <p>{panel.you ? fill(t.waYou, { you: panel.you }) : t.waNotYou}</p>
          <div className="buttons"><button type="button" className="primary" onClick={onDone}>{t.waDone}</button></div>
        </>
      ));
  }
}

function Doctor({ t, panel }: { t: SetupTexts; panel: Extract<PanelState, { kind: "doctor" }> }) {
  if (panel.error) return <p className="notice">{panel.error}</p>;
  if (!panel.items) return <p className="muted">{t.doctorRunning}</p>;
  const bad = panel.items.filter((i) => !i.ok).length;
  return (
    <>
      <p className={`sum ${bad ? "bad" : "ok"}`}>{bad ? fill(t.doctorBad, { n: bad }) : t.doctorOk}</p>
      <ul className="checks">
        {panel.items.map((item, i) => (
          <li key={i} className={item.ok ? "ok" : "bad"}>
            <i>{item.ok ? "✓" : "✗"}</i>
            <div>
              <span><Linkify text={item.text} /></span>
              {item.fix && <small><Linkify text={item.fix} /></small>}
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function Logs({ t, text, onRefresh }: { t: SetupTexts; text: string; onRefresh: () => void }) {
  const pre = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (pre.current) pre.current.scrollTop = pre.current.scrollHeight;     // the newest at the bottom, in view
  }, [text]);
  return (
    <>
      <pre className="log" ref={pre}>{text || "—"}</pre>
      <div className="row end"><button type="button" className="ghost" onClick={onRefresh}>{t.refresh}</button></div>
    </>
  );
}

function AccountsForm({ t, panel, onAccounts }: {
  t: SetupTexts; panel: Extract<PanelState, { kind: "accounts" }>; onAccounts: Props["onAccounts"];
}) {
  const [form, setForm] = useState<Accounts>({ username: "", name: "", password: "", repeat: "" });
  const field = (name: keyof Accounts) => ({
    value: form[name],
    onChange: (e: { target: { value: string } }) => setForm((f) => ({ ...f, [name]: e.target.value })),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onAccounts(form);
  };
  return (
    <>
      <p className="muted">{t.waLead}</p>
      <form className="wa-form" autoComplete="off" onSubmit={submit}>
        <label><span>{t.waUser}</span><input autoComplete="username" spellCheck={false} maxLength={64} autoFocus {...field("username")} /></label>
        <label><span>{t.waName}</span><input autoComplete="name" maxLength={200} {...field("name")} /></label>
        <label><span>{t.waPw}</span><input type="password" autoComplete="new-password" {...field("password")} /></label>
        <label><span>{t.waPw2}</span><input type="password" autoComplete="new-password" {...field("repeat")} /></label>
        {panel.error && <p className="notice" role="alert">{panel.error}</p>}
        <div className="buttons">
          <button type="submit" className="primary" disabled={panel.working}>{t.waMake}</button>
          <button type="button" className="ghost" disabled={panel.working} onClick={() => onAccounts(null)}>{t.waOnlyOwner}</button>
        </div>
      </form>
    </>
  );
}
