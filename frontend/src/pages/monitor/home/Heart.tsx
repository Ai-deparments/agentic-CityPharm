/* The business page's heart (docs/business-home.md → The heart): whether the AI staff can think, i.e. whether Claude —
   the company's subscription or its API key — is connected. Connected: a calm card in the middle of the page, the plug
   seated in the core, the core beating and the agents flowing in to it. Not connected: the card goes to the top of the
   page, the plug is pulled out, the core goes grey and the agents stop. The usage limit reached (signed in, nothing
   left until it resets): the plug stays in, the core rests amber, the card says when it comes back and offers an API
   key to keep going. Who may change keys (settings.manage) gets
   Connect Claude: the subscription's own sign-in (its code pasted back here) or an API key. The status is what the
   server keeps (GET /api/business/provider, the scheduler's free check); Check again asks now. */
import { useEffect, useRef, useState } from "react";
import { fill } from "../../../lib/i18n";
import { vars } from "../bits";
import { useMonitor } from "../context";
import { ConfirmDialog, DialogForm, InputRow } from "../Modal";
import { homeTexts } from "./texts";
import type { ProviderStatus } from "./types";

const AGENTS = [0, 60, 120, 180, 240, 300];               // six of the AI staff around the core, by angle

/** The drawing: a core with a socket on top, a plug on a cable from above, the agents around it. */
function HeartArt({ on, limit }: { on: boolean; limit: boolean }) {
  return (
    <svg className="hb-art" viewBox="0 0 160 120" role="img" aria-hidden="true">
      <g className="hb-agents">
        {AGENTS.map((a, i) => (
          <g key={a} transform={`rotate(${a} 80 66)`}>
            <circle className="hb-agent" cx="80" cy="22" r="4.5" style={vars({ d: i })} />
          </g>
        ))}
      </g>
      {on && <circle className="hb-ring" cx="80" cy="66" r="20" />}
      <circle className="hb-core" cx="80" cy="66" r="20" />
      <rect className="hb-socket" x="73" y="44" width="14" height="5" rx="1.5" />
      <g className="hb-plug">
        <line className="hb-cable" x1="80" y1="-40" x2="80" y2="30" />
        <rect className="hb-plug-head" x="72" y="29" width="16" height="12" rx="3" />
        <line className="hb-prong" x1="76.5" y1="41" x2="76.5" y2="46" />
        <line className="hb-prong" x1="83.5" y1="41" x2="83.5" y2="46" />
      </g>
      {!on && !limit && (
        <g className="hb-spark">
          <path d="M92 40 l6 -5 M93 46 l8 0 M92 52 l6 5" />
        </g>
      )}
    </svg>
  );
}

export function Heart({ status, onChange }: { status: ProviderStatus; onChange: (s: ProviderStatus) => void }) {
  const { lang, server, f, can, openModal, closeModal, toast } = useMonitor();
  const s = homeTexts[lang];
  const may = can("settings.manage");
  const on = status.connected;
  const limit = !on && status.needs === "limit";          // signed in, but the usage limit ran out: plugged in, resting
  const resets = status.resets ? f.full(status.resets) : status.resets_text || "";
  const connect = () => openModal(<ConnectDialog status={status} onChange={onChange} />);
  const disconnect = () => openModal(
    <ConfirmDialog title={s.discTitle} lead={s.discLead} go={s.discGo} tone="danger" action={async () => {
      onChange(await server.post<ProviderStatus>("/api/business/provider/disconnect", {}, lang));
      toast(s.disconnected);
      closeModal();
    }} />,
  );
  const check = async () => {
    try {
      const next = await server.post<ProviderStatus>("/api/business/provider/check", {}, lang);
      onChange(next);
      toast(next.connected ? s.connected : s.stillDown);
    } catch {
      toast(s.stillDown);
    }
  };
  return (
    <section className={on ? "hb on" : limit ? "hb off limit" : "hb off"} id="hm-heart" aria-live="polite"
             aria-labelledby="hm-heart-title">
      <HeartArt on={on} limit={limit} />
      <div className="hb-text">
        <h2 id="hm-heart-title">{on ? s.heartOn : limit ? s.heartLimit : s.heartOff}</h2>
        <p>
          {on ? s.heartOnSub : limit ? s.heartLimitSub : s.heartOffSub}
          {limit && resets && <span className="hb-since">{" "}{fill(s.heartLimitAt, { t: resets })}</span>}
          {!on && !limit && status.since && <span className="hb-since">{" "}{fill(s.heartSince, { t: f.ago(status.since) })}</span>}
        </p>
        {on && <small className="hb-via">
          {status.provider === "api" ? s.heartViaApi : status.via === "token" ? s.heartViaToken : s.heartViaSub}
        </small>}
      </div>
      <div className="hb-actions">
        {may && !on && <button type="button" className="btn primary" onClick={connect}>{limit ? s.heartLimitKey : s.heartConnect}</button>}
        {may && !on && <button type="button" className="btn" onClick={check}>{s.heartCheck}</button>}
        {may && on && <button type="button" className="btn sm" onClick={connect}>{s.heartManage}</button>}
        {may && (on || limit) && <button type="button" className="btn sm" onClick={disconnect}>{s.heartDisconnect}</button>}
        {!may && !on && <span className="hint">{s.heartAskOwner}</span>}
      </div>
    </section>
  );
}

function field(form: HTMLFormElement, id: string): string {
  return form.querySelector<HTMLInputElement>(`#${id}`)?.value ?? "";
}

/** Connect Claude: the subscription's own sign-in (start it, open Claude's page, paste its code), a setup token made
 *  from it (`claude setup-token`), or an API key. */
export function ConnectDialog({ status, onChange }: { status: ProviderStatus; onChange: (s: ProviderStatus) => void }) {
  const { lang, server, closeModal, toast } = useMonitor();
  const s = homeTexts[lang];
  const [tab, setTab] = useState<"sub" | "token" | "key">(
    status.provider === "api" || status.needs === "limit" ? "key" : status.via === "token" ? "token" : "sub");
  const [url, setUrl] = useState("");
  const pending = useRef(false);                          // a sign-in started here and not finished
  useEffect(() => () => {                                 // closed half-way: the server drops the waiting sign-in
    if (pending.current) server.post("/api/business/provider/login/cancel", {}, lang).catch(() => undefined);
  }, [server, lang]);

  const done = (next: ProviderStatus) => {
    if (!next.connected) throw new Error(s.stillDown);
    pending.current = false;
    onChange(next);
    toast(s.connected);
    closeModal();
  };
  return (
    <>
      <h3>{s.connTitle}</h3>
      <p className="lead">{s.connLead}</p>
      <div className="hb-tabs" role="tablist" aria-label={s.connTitle}>
        <button type="button" role="tab" id="hb-tab-sub" aria-selected={tab === "sub"} className={tab === "sub" ? "on" : undefined}
                onClick={() => setTab("sub")}>{s.connSub}</button>
        <button type="button" role="tab" id="hb-tab-token" aria-selected={tab === "token"} className={tab === "token" ? "on" : undefined}
                onClick={() => setTab("token")}>{s.connToken}</button>
        <button type="button" role="tab" id="hb-tab-key" aria-selected={tab === "key"} className={tab === "key" ? "on" : undefined}
                onClick={() => setTab("key")}>{s.connKey}</button>
      </div>
      {tab === "sub" && !url && (
        <DialogForm go={s.connStart} onSubmit={async () => {
          const r = await server.post<{ url: string }>("/api/business/provider/login", {}, lang);
          pending.current = true;
          setUrl(r.url);
        }}>
          <p className="hint">{s.connSubLead}</p>
        </DialogForm>
      )}
      {tab === "sub" && url && (
        <DialogForm go={s.connConnect} onSubmit={async (form) => {
          done(await server.post<ProviderStatus>("/api/business/provider/login/code", { code: field(form, "hb-code") }, lang));
        }}>
          <ol className="hb-steps">
            <li><a href={url} target="_blank" rel="noopener noreferrer" id="hb-signin">{s.connOpenLink}</a></li>
            <li><InputRow id="hb-code" label={s.connCode} type="text" required maxLength={400} autoComplete="off" /></li>
          </ol>
        </DialogForm>
      )}
      {tab === "token" && (
        <DialogForm go={s.connConnect} onSubmit={async (form) => {
          done(await server.post<ProviderStatus>("/api/business/provider/token", { token: field(form, "hb-token") }, lang));
        }}>
          <p className="hint">{s.connTokenLead}</p>
          <InputRow id="hb-token" label={s.connTokenLabel} type="password" required maxLength={400} autoComplete="off" />
        </DialogForm>
      )}
      {tab === "key" && (
        <DialogForm go={s.connConnect} onSubmit={async (form) => {
          done(await server.post<ProviderStatus>("/api/business/provider/key", { key: field(form, "hb-key") }, lang));
        }}>
          <p className="hint">{s.connKeyLead}</p>
          <InputRow id="hb-key" label={s.connKeyLabel} type="password" required maxLength={400} autoComplete="off" />
        </DialogForm>
      )}
    </>
  );
}
