/* Another system for a kind of question (monitor.js switchDialog): for each capability another catalog system can
   answer, this one (now) or one of the others. Each change is its own request (and restart), in capability order; the
   spreadsheet system whose table is not chosen yet sends the person to the Spreadsheets page instead.
   It draws its own form (as the Connect dialog does) rather than the frame's DialogForm: DialogForm marks itself
   closed in an effect's cleanup only, which StrictMode (main.tsx, `npm run dev`) runs once right after mounting, so
   it would never show a refusal nor enable Save again (Modal.tsx: see the report). */
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../../../lib/api";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import { DialogError } from "./DialogError";
import type { SwitchAnswer, System } from "./types";

export function SwitchDialog({ sys, onDone }: { sys: System; onDone: () => void }) {
  const { t, lang, server, toast, closeModal } = useMonitor();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;                                 // set again on every mount: StrictMode unmounts once
    return () => { alive.current = false; };
  }, []);
  const caps = sys.capabilities.filter((c) => c.others.length);

  /** The changes, one request each; throws the refusal that stops them (the sheet.pick one goes to #sheets). */
  async function save(form: HTMLFormElement): Promise<void> {
    let changed = 0;
    for (const c of caps) {
      const pick = new FormData(form).get(`sw-${c.id}`);
      if (typeof pick !== "string" || !pick || pick === sys.id) continue;
      try {
        const res = await server.post<SwitchAnswer>("/api/data/connections/switch",
          { capability: c.id, connector: pick }, lang);
        changed += 1;
        toast(res.message);
      } catch (err) {
        if (err instanceof ApiError && err.code === "sheet.pick") {
          if (alive.current) closeModal();
          toast(errorText(err));
          window.location.hash = "#sheets";
          return;
        }
        if (changed) onDone();                             // the cards behind show what was changed before it
        throw err;
      }
    }
    if (alive.current) closeModal();                       // closed meanwhile: leave whatever dialog is open now
    onDone();
  }

  /** The old openModal's submit: Save waits, the box hides, a refusal shows in it (even an empty one). */
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    setBusy(true);
    setError(null);
    try {
      await save(form);
    } catch (err) {
      if (alive.current) setError(errorText(err));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  return (
    <>
      <h3>{t.changeSystem}</h3>
      <DialogError error={error} />
      <form onSubmit={submit}>
        {caps.map((c) => (
          <div className="field-row" key={c.id}>
            <span>{fill(t.switchTitle, { cap: c.name })}</span>
            <div className="roles-pick">
              <label className="role-opt">
                <input type="radio" name={`sw-${c.id}`} value={sys.id} defaultChecked />
                <b>{sys.name}</b>
                <small>{t.current}</small>
              </label>
              {c.others.map((o) => (
                <label className="role-opt" key={o.id}>
                  <input type="radio" name={`sw-${c.id}`} value={o.id} />
                  <b>{o.name}</b>
                  <small>{o.can_real ? t.stReady : o.status === "planned" ? t.stPlanned : t.stDemoOnly}</small>
                </label>
              ))}
            </div>
          </div>
        ))}
        <div className="actions">
          <button type="button" className="btn" onClick={closeModal}>{t.cancel}</button>
          <button type="submit" className="btn primary" disabled={busy}>{t.save2}</button>
        </div>
      </form>
    </>
  );
}
