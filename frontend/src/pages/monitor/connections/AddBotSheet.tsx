/* "Add a bot" (Connections → Telegram bots): a sheet that rises from the bottom with three numbered steps — the bot's
   name, the AI staff member who answers in it (the company's agents by department), and the token @BotFather gave.
   The server checks the token (its form, not one of the company's bots, then Telegram's getMe), adds the bot as a
   front answering as that agent, saves the token in the company's .env and restarts the company; the token is typed
   here only, never filled from or sent back by the server. The seller's case: while the seller desk has no bot of
   its own, a bot for the seller becomes the desk's bot for customers (seller.manage), its conversations on Marketing →
   Messages. Like the Connect dialog, it draws its own form so a refusal shows in its box. */
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Icon } from "../../../components/Icon";
import { errorText } from "../bits";
import { useMonitor } from "../context";
import { upTop } from "../Modal";
import { botTexts } from "./botTexts";
import { DialogError } from "./DialogError";
import type { BotAnswer, BotsInfo } from "./types";

const BOTFATHER = "https://t.me/BotFather";

/** "Use {botfather}" with the name as a link (the text's own words around it, in either language). */
function WithBotFather({ text }: { text: string }) {
  const [before, after] = text.split("{botfather}");
  return (
    <>
      {before}
      <a className="linky" href={BOTFATHER} target="_blank" rel="noopener noreferrer">@BotFather</a>
      {after}
    </>
  );
}

export function AddBotSheet({ info, onSaved }: { info: BotsInfo; onSaved: () => void }) {
  const { t, lang, can, server, toast, closeModal } = useMonitor();
  const b = botTexts[lang];
  const [agent, setAgent] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;                                 // set again on every mount: StrictMode unmounts once
    return () => { alive.current = false; };
  }, []);

  const seller = Boolean(agent) && agent === info.seller.agent;
  const blocked = seller && !info.seller.bot && !can("seller.manage");   // the desk's bot is seller.manage's
  const hint = !seller ? b.agentHint : info.seller.bot ? b.sellerTaken : blocked ? b.sellerNotYours : b.sellerHint;

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const el = e.currentTarget;
    const form = new FormData(el);
    setBusy(true);
    setError(null);
    try {
      const res = await server.post<BotAnswer>("/api/data/bots/add", {
        label: String(form.get("label") || "").trim(),
        agent,
        token: String(form.get("token") || "").trim(),
      }, lang);
      if (alive.current) closeModal();                    // closed meanwhile: leave whatever dialog is open now
      toast(res.message + (res.restarted ? ` ${t.restarted}` : ""));
      onSaved();
    } catch (err) {
      if (alive.current) {
        setError(errorText(err));
        upTop(el);                                        // the refusal's box, at the top, in view
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  return (
    <div className="bot-sheet">
      <header className="bot-sheet-head">
        <span className="bot-sheet-ico"><Icon name="telegram" /></span>
        <div>
          <h3>{b.sheetTitle}</h3>
          <p className="lead">{b.sheetLead}</p>
        </div>
      </header>
      <DialogError error={error} />
      <form onSubmit={submit} autoComplete="off">
        <ol className="bot-steps">
          <li className="field-row">
            <label htmlFor="bot-label">{b.nameLabel}</label>
            <input className="input" id="bot-label" name="label" maxLength={60} required spellCheck={false}
                   placeholder={b.namePlaceholder} aria-describedby="bot-label-hint" />
            <small className="hint" id="bot-label-hint">{b.nameHint}</small>
          </li>
          <li className="field-row">
            <label htmlFor="bot-agent">{b.agentLabel}</label>
            <select className="input" id="bot-agent" name="agent" required value={agent} aria-describedby="bot-agent-hint"
                    onChange={(e) => setAgent(e.currentTarget.value)}>
              <option value="" disabled>{b.agentPick}</option>
              {info.departments.map((d) => (
                <optgroup key={d.id} label={d.name}>
                  {d.agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                </optgroup>
              ))}
            </select>
            <small className={seller && !info.seller.bot && !blocked ? "hint bot-hint seller" : "hint bot-hint"}
                   id="bot-agent-hint" data-hint aria-live="polite">
              {seller && <Icon name={blocked ? "lock" : "chat"} className="i sm" />}
              <span>{hint}</span>
            </small>
          </li>
          <li className="field-row">
            <label htmlFor="bot-token">{b.tokenLabel}</label>
            <span className="input-wrap">
              <Icon name="shield" />
              <input className="input" id="bot-token" name="token" type="password" required spellCheck={false}
                     autoComplete="new-password" placeholder={b.tokenPlaceholder} aria-describedby="bot-token-hint" />
            </span>
            <small className="hint" id="bot-token-hint"><WithBotFather text={b.tokenHint} /></small>
          </li>
        </ol>
        <p className="note bot-note"><Icon name="people" className="i sm" /> {b.note}</p>
        <div className="actions">
          <button type="button" className="btn" onClick={closeModal}>{t.cancel}</button>
          <button type="submit" className="btn primary" disabled={busy || blocked}>
            <Icon name="telegram" className="i sm" />{busy ? b.saving : b.save}
          </button>
        </div>
      </form>
    </div>
  );
}
