/* Signing in to a system that takes an account instead of keys (a Higgsfield subscription), inside its Connect dialog:
   1. open the sign-in page (a link the server made for this try), 2. paste back the address the browser landed on —
   a page at 127.0.0.1 that does not open, which is expected. The server keeps what comes of it and says whose plan it is
   and its credits; nothing of the sign-in itself ever comes to the page. Signed in already: whose, and sign out. */
import { useEffect, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import { moreTexts } from "./moreTexts";
import type { ChangeAnswer, SignInStart, System } from "./types";

const PATH = "/api/data/connections/signin";

/** Only the sign-in service's own https address is opened. */
function httpsOnly(url: string): string {
  return /^https:\/\//i.test(url || "") ? url : "";
}

export function SignInBox({ sys, onDone }: { sys: System; onDone: (text: string) => void }) {
  const { t, lang, server } = useMonitor();
  const m = moreTexts[lang];
  const [signed, setSigned] = useState(Boolean(sys.signin?.signed_in));
  const [url, setUrl] = useState("");
  const [pasted, setPasted] = useState("");
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  async function ask<T>(body: Record<string, string>, then: (answer: T) => void) {
    setBusy(true);
    setSaid(null);
    try {
      const answer = await server.post<T>(PATH, { connector: sys.id, ...body }, lang);
      if (alive.current) then(answer);
    } catch (err) {
      if (alive.current) setSaid({ ok: false, text: errorText(err) });
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  const start = () => ask<SignInStart>({ step: "start" }, (a) => { setPasted(""); setUrl(httpsOnly(a.url)); });
  const finish = () => ask<ChangeAnswer>({ step: "finish", pasted: pasted.trim() }, (a) => {
    setSigned(true);
    setUrl("");
    setPasted("");
    const text = a.message + (a.restarted ? ` ${t.restarted}` : "");
    setSaid({ ok: true, text });
    onDone(text);
  });
  const forget = () => ask<ChangeAnswer>({ step: "forget" }, (a) => {
    setSigned(false);
    setUrl("");
    setSaid({ ok: true, text: a.message });
    onDone(a.message);
  });

  return (
    <section className="signin-box" aria-label={m.signTitle} data-signed={signed ? "yes" : "no"}>
      <header>
        <Icon name={signed ? "check" : "key"} className="i sm" />
        <b>{signed ? m.signedIn : m.signTitle}</b>
        {signed && (
          <button type="button" className="btn small" data-signin="forget" disabled={busy} onClick={() => void forget()}>
            {m.signOut}
          </button>
        )}
      </header>
      <p className="hint">{signed ? m.signedNote : m.signLead}</p>
      <div className="signin-steps">
        <button type="button" className={signed ? "btn small" : "btn small primary"} data-signin="start" disabled={busy}
                onClick={() => void start()}>
          <Icon name="external" className="i sm" />{signed ? m.signAgain : m.signStart}
        </button>
        {url && (
          <>
            <a className="linky" href={url} target="_blank" rel="noopener noreferrer" data-signin="link">
              <Icon name="external" className="i sm" /> {m.signLink}
            </a>
            <label className="field-row" htmlFor={`signin-${sys.id}`}>
              <span>{m.signPaste}</span>
              <input className="input" id={`signin-${sys.id}`} type="text" autoComplete="off" spellCheck={false}
                     value={pasted} placeholder="http://127.0.0.1/callback?code=…"
                     onChange={(e) => setPasted(e.currentTarget.value)} />
              <small className="hint">{m.signPasteHint}</small>
            </label>
            <button type="button" className="btn small primary" data-signin="finish" disabled={busy || !pasted.trim()}
                    onClick={() => void finish()}>
              <Icon name="check" className="i sm" />{m.signFinish}
            </button>
          </>
        )}
      </div>
      {said && (
        <div className={said.ok ? "hint-box" : "hint-box bad"} role={said.ok ? "status" : "alert"}>
          <Icon name={said.ok ? "check" : "alert"} className="i sm" /><span>{said.text}</span>
        </div>
      )}
    </section>
  );
}
