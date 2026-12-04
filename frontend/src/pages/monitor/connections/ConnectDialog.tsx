/* Connect a system (monitor.js connectDialog, keyValues, the #try-keys check): its keys as the connector's env_help
   describes them, typed — never filled from the server, which only says whether each one is saved — tried with
   Check (nothing is saved), then saved with "Save and use real data". An empty field keeps the saved key.
   A key that is a file's content (env_help `file: .json`: a Google service account's key) is pasted into a box or its
   file chosen; the server checks it and keeps it on one line. The spreadsheet system's dialog only saves its Google key
   ("Save the key"): how it answers is set on the Spreadsheets page, and before anything uses it there is nothing to
   check. */
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import { CheckOutput, type CheckState } from "./CheckReport";
import { DialogError } from "./DialogError";
import { moreTexts } from "./moreTexts";
import { SignInBox } from "./SignInBox";
import type { ChangeAnswer, CheckReportData, Key, KeysAnswer, System } from "./types";

/** A key file larger than this is not a key (a service account's JSON key is about 2.4 KB; the server takes 8 KB). */
const KEY_FILE_MAX = 8192;

/** The keys typed: every field with something in it, trimmed (an empty one keeps the saved key). */
export function keyValues(form: HTMLFormElement): Record<string, string> {
  const out: Record<string, string> = {};
  form.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input[data-var], textarea[data-var]").forEach((el) => {
    const value = el.value.trim();
    if (value && el.dataset.var) out[el.dataset.var] = value;
  });
  return out;
}

/** Only a web address opens as the documentation link (the catalog's text, not checked by the old page). */
function webAddress(url: string): string {
  return /^https?:\/\//i.test(url || "") ? url : "";
}

type Chosen = { name: string; text: string };

/** A key that is a file's content: a box to paste it in, or its file chosen (read here, sent only with Check or Save). */
function FileKey({ k, chosen, onChosen, onProblem }: {
  k: Key;
  chosen: Chosen | undefined;
  onChosen: (file: Chosen | null) => void;
  onProblem: (text: string) => void;
}) {
  const { lang } = useMonitor();
  const m = moreTexts[lang];
  const input = useRef<HTMLInputElement>(null);

  async function choose(file: File | undefined) {
    if (!file) return;
    if (file.size > KEY_FILE_MAX) {
      onProblem(m.keyFileBig);
      return;
    }
    try {
      onChosen({ name: file.name, text: await file.text() });
    } catch {
      onProblem(m.keyFileUnread);
    }
  }

  return (
    <>
      {chosen ? (
        <span className="key-file" data-chosen={k.var}>
          <Icon name="doc" className="i sm" /><span>{fill(m.keyFileChosen, { name: chosen.name })}</span>
          <button type="button" className="btn small" onClick={() => onChosen(null)}>{m.keyFileClear}</button>
        </span>
      ) : (
        <textarea className={k.secret ? "input key-text secret" : "input key-text"} id={`key-${k.var}`} data-var={k.var}
                  rows={5} spellCheck={false} autoComplete="off" autoCapitalize="off"
                  placeholder={k.set ? m.pasteSaved : m.pasteKey} />
      )}
      <span className="key-file-pick">
        <button type="button" className="btn small" data-pick={k.var} onClick={() => input.current?.click()}>
          <Icon name="upload" className="i sm" />{m.chooseKeyFile}
        </button>
        <input type="file" hidden accept={k.file} ref={input} data-file-for={k.var}
               onChange={(e) => {
                 const file = e.currentTarget.files?.[0];
                 e.currentTarget.value = "";                // the same file chosen again is a new choice
                 void choose(file);
               }} />
      </span>
    </>
  );
}

export function ConnectDialog({ sys, onSaved }: { sys: System; onSaved: () => void }) {
  const { t, lang, server, toast, closeModal } = useMonitor();
  const m = moreTexts[lang];
  const form = useRef<HTMLFormElement>(null);
  const [error, setError] = useState<string | null>(null);   // null: nothing failed; "" still shows the box
  const [busy, setBusy] = useState(false);
  const [check, setCheck] = useState<CheckState | null>(null);
  const [files, setFiles] = useState<Record<string, Chosen>>({});
  const checks = useRef(0);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  const keysOnly = sys.sheets;                             // the spreadsheet system: its Google key, nothing else
  const canCheck = !keysOnly || sys.capabilities.length > 0;
  const caps = (sys.offer?.length ? sys.offer : sys.capabilities.map((c) => c.name)).join(", ");
  const docs = webAddress(sys.docs);

  /** What was typed or chosen: the fields, and the files chosen in place of their boxes. */
  function values(): Record<string, string> {
    const out = form.current ? keyValues(form.current) : {};
    for (const [name, file] of Object.entries(files)) {
      if (file.text.trim()) out[name] = file.text.trim();
    }
    return out;
  }

  async function tryKeys() {
    if (!form.current) return;
    const mine = ++checks.current;                        // a newer Check replaces an older one still asking
    setCheck({ kind: "busy", name: sys.name });
    let next: CheckState;
    try {
      const report = await server.post<CheckReportData>("/api/data/connections/check",
        { connector: sys.id, values: values() }, lang);
      next = { kind: "done", report };
    } catch (err) {
      next = { kind: "error", message: errorText(err) };
    }
    if (alive.current && mine === checks.current) setCheck(next);
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const given = values();
    setBusy(true);
    setError(null);
    try {
      const res = keysOnly
        ? await server.post<KeysAnswer>("/api/data/connections/keys", { connector: sys.id, values: given }, lang)
        : await server.post<ChangeAnswer>("/api/data/connections/connect", { connector: sys.id, values: given }, lang);
      if (alive.current) closeModal();                    // closed meanwhile: leave whatever dialog is open now
      toast(res.message + (res.restarted ? ` ${t.restarted}` : ""));
      onSaved();
    } catch (err) {
      if (alive.current) setError(errorText(err));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  return (
    <>
      <h3>{keysOnly ? m.keyTitle : fill(t.connectTitle, { name: sys.name })}</h3>
      <p className="lead">{keysOnly ? m.keyLead : fill(t.connectLead, { caps, name: sys.name })}</p>
      {(sys.replaces || []).length > 0 && (
        <p className="note">{fill(m.replacesNote, { names: (sys.replaces || []).join(", ") })}</p>
      )}
      <DialogError error={error} />
      {sys.signin && <SignInBox sys={sys} onDone={(text) => { toast(text); onSaved(); }} />}
      <form ref={form} onSubmit={submit}>
        {sys.keys.some((k) => k.brands) && (
          <p className="note" data-brands-note><Icon name="camera" className="i sm" /> {m.brandsElsewhere}</p>
        )}
        {sys.keys.filter((k) => !k.brands && k.typed !== false).map((k) => k.file ? (
          // its own buttons sit beside the box, so the row is not one <label> (a label holds one control)
          <div className="field-row" key={k.var}>
            <label htmlFor={`key-${k.var}`}>{k.label || k.var} <code>{k.var}</code></label>
            <FileKey k={k} chosen={files[k.var]} onProblem={(text) => setError(text)}
                     onChosen={(file) => {
                       setError(null);
                       setFiles((old) => {
                         const next = { ...old };
                         if (file) next[k.var] = file;
                         else delete next[k.var];
                         return next;
                       });
                     }} />
            {k.where && <small className="hint">{fill(t.whereKey, { w: k.where })}</small>}
            {k.account && <small className="hint">{fill(m.shareWith, { email: k.account })}</small>}
          </div>
        ) : (
          <label className="field-row" htmlFor={`key-${k.var}`} key={k.var}>
            <span>{k.label || k.var} <code>{k.var}</code></span>
            <span className="input-wrap">
              {k.secret && <Icon name="shield" />}
              <input className="input" id={`key-${k.var}`} data-var={k.var} type={k.secret ? "password" : "text"}
                     autoComplete={k.secret ? "new-password" : "off"} spellCheck={false}
                     placeholder={k.set ? t.keepKey : k.example || ""} />
            </span>
            {k.where && <small className="hint">{fill(t.whereKey, { w: k.where })}</small>}
          </label>
        ))}
        {docs && (
          <a className="linky small-link" href={docs} target="_blank" rel="noopener noreferrer">
            <Icon name="external" className="i sm" /> {keysOnly ? m.keyDocs : fill(t.docsLink, { name: sys.name })}
          </a>
        )}
        <p className="note">{fill(t.copies, { c: sys.copies })} · {sys.personal_data ? t.personalYes : t.personalNo}</p>
        <div id="check-out">{check && <CheckOutput state={check} />}</div>
        <div className="actions">
          <button type="button" className="btn" onClick={closeModal}>{t.cancel}</button>
          {canCheck && (
            <button type="button" className="btn" id="try-keys" onClick={() => void tryKeys()}>
              <Icon name="refresh" className="i sm" />{t.checkBtn}
            </button>
          )}
          <button type="submit" className="btn primary" disabled={busy}>{keysOnly ? m.saveKey : t.saveReal}</button>
        </div>
      </form>
    </>
  );
}
