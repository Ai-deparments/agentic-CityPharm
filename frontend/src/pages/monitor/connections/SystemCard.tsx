/* One outside system (monitor.js renderConnections' card, stateChip): what it answers, who asks it, its keys (saved
   or missing — never a value), when it was last checked, and, for those who manage settings, what can be done. The
   spreadsheet system also shows the e-mail its Google key belongs to (the sheets are shared with it), and is listed
   before anything uses it, for that key. */
import { useEffect, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { useTick } from "../bits";
import { useMonitor } from "../context";
import type { MonitorTexts } from "../texts";
import { CheckOutput, type CheckState } from "./CheckReport";
import { moreTexts } from "./moreTexts";
import type { Key, LastCheck, System, SystemState } from "./types";

/** A card's buttons (the old data-sys values; "key": the spreadsheet system's Google key). */
export type SystemAct = "connect" | "key" | "check" | "demo" | "off" | "on" | "switch";

const STATE_CHIP: Record<Exclude<SystemState, "unused">, [string, keyof MonitorTexts]> = {
  real: ["real", "stReal"], demo: ["demo", "stDemo"], off: ["none", "stOff"], keys: ["err", "stKeys"],
  mixed: ["demo", "stMixed"], sheet: ["err", "stSheet"],
};

export function StateChip({ state }: { state: string }) {
  const { t, lang } = useMonitor();
  if (state === "unused") return <span className="src none">{moreTexts[lang].stUnused}</span>;
  const [cls, key] = STATE_CHIP[state as keyof typeof STATE_CHIP] || STATE_CHIP.demo;
  return <span className={`src ${cls}`}>{t[key] as string}</span>;
}

/** Copies a text the person needs elsewhere (the e-mail to share a Google sheet with), where the browser allows it. */
function CopyButton({ text }: { text: string }) {
  const { lang } = useMonitor();
  const m = moreTexts[lang];
  const [done, setDone] = useState(false);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  if (!navigator.clipboard) return null;
  return (
    <button type="button" className="btn small" data-copy={text} onClick={() => {
      void navigator.clipboard.writeText(text).then(() => {
        setDone(true);
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => setDone(false), 2000);
      }, () => {});
    }}>
      <Icon name={done ? "check" : "link"} className="i sm" />{done ? m.copied : m.copy}
    </button>
  );
}

/** What a saved key says of itself: the Google service account's e-mail to share sheets with, or why it is not one. */
function KeyAccount({ k }: { k: Key }) {
  const { lang } = useMonitor();
  if (k.problem) return <div className="hint-box bad" data-key-problem={k.var}><Icon name="alert" className="i sm" /><span>{k.problem}</span></div>;
  if (!k.account) return null;
  const [before, after] = moreTexts[lang].shareWith.split("{email}");
  return (
    <div className="share-with" data-account={k.var}>
      <Icon name="people" className="i sm" />
      <span>{before}<code>{k.account}</code>{after}</span>
      <CopyButton text={k.account} />
    </div>
  );
}

/** "+0500" → "+05:00": the server writes the offset without its colon, which the standard date format does not
 *  promise to read. */
export function isoTime(at: string): string {
  return String(at || "").replace(/([+-]\d{2})(\d{2})$/, "$1:$2");
}

/** "Checked 5 min ago: 3 of 3 questions answered", kept up to date like every "… ago" of the page. */
function CheckedLine({ last }: { last: LastCheck }) {
  const { t, f } = useMonitor();
  useTick(30000);
  return (
    <span className={last.ok ? "note" : "note bad-text"}>
      {fill(last.ok ? t.checkedAgo : t.checkedFail, { t: f.ago(isoTime(last.at)), p: last.passed, n: last.total })}
    </span>
  );
}

export function SystemCard({ sys, manage, check, busy, onAct }: {
  sys: System;
  manage: boolean;
  /** This card's own check, while it asks and until the next reload after it. */
  check: CheckState | undefined;
  /** A change of mode is on its way: its buttons wait. */
  busy: boolean;
  onAct: (act: SystemAct, sys: System) => void;
}) {
  const { t, lang } = useMonitor();
  const m = moreTexts[lang];
  const unused = sys.state === "unused";
  const offer = sys.offer ?? [];                          // offered before anything uses it: what it would answer
  const caps = (offer.length ? offer : sys.capabilities.map((c) => c.name)).join(" · ");
  const depts = sys.departments.slice(0, 3).join(", ") + (sys.departments.length > 3 ? " …" : "");
  const used = sys.agents ? fill(t.usedBy, { n: sys.agents, d: depts }) : t.usedNone;
  const primary = sys.state === "real" ? "btn small" : "btn small primary";
  return (
    <article className={`sys st-${sys.state}`} data-id={sys.id}>
      <header>
        <span className="sys-ico"><Icon name="plug" /></span>
        <div className="sys-name"><b>{sys.name}</b><small>{caps}</small></div>
        <StateChip state={sys.state} />
      </header>
      <div className="sys-body">
        <div className="note">
          {unused ? (offer.length ? fill(m.offerNote, { caps: offer.join(", "), n: sys.agents }) : m.unusedNote) : used}
        </div>
        {(sys.replaces || []).length > 0 && (
          <div className="hint-box"><Icon name="alert" className="i sm" />
            <span>{fill(m.replacesNote, { names: (sys.replaces || []).join(", ") })}</span></div>
        )}
        {sys.keys.length > 0 && (
          <div className="keys">
            {sys.keys.filter((k) => !(sys.signin && k.optional && !k.set)).map((k) => (
              <span key={k.var} className={`key ${k.set ? "ok" : sys.state === "keys" ? "no" : "unset"}`} title={k.var}>
                <Icon name={k.set ? "check" : "alert"} className="i sm" />
                {k.label || k.var} · {k.set ? t.keySaved : t.keyMissing}
              </span>
            ))}
          </div>
        )}
        {sys.keys.map((k) => <KeyAccount key={k.var} k={k} />)}
        {!sys.can_real && (
          <div className="hint-box"><Icon name="alert" className="i sm" /><span>{t.demoOnly}</span></div>
        )}
        {sys.state === "sheet" && (
          <div className="hint-box bad">
            <Icon name="table" className="i sm" /><span>{fill(t.shPickFor, { caps: sys.unmapped.join(", ") })}</span>
          </div>
        )}
        {!unused && (
          <div className="sys-check">
            {check ? <CheckOutput state={check} />
              : sys.last_check ? <CheckedLine last={sys.last_check} />
              : <span className="note">{t.notChecked}</span>}
          </div>
        )}
      </div>
      {manage && (
        <footer className="sys-actions">
          {sys.sheets ? (
            <a className={primary} href="#sheets"><Icon name="table" className="i sm" />{t.shGo}</a>
          ) : sys.can_real ? (
            <button type="button" className={primary} data-sys="connect" onClick={() => onAct("connect", sys)}>
              <Icon name="plug" className="i sm" />{sys.state === "real" ? t.keysBtn : t.connectBtn}
            </button>
          ) : null}
          {sys.sheets && sys.keys.length > 0 && (
            <button type="button" className="btn small" data-sys="key" onClick={() => onAct("key", sys)}>
              <Icon name="key" className="i sm" />{m.googleKeyBtn}
            </button>
          )}
          {!unused && (
            <button type="button" className="btn small" data-sys="check" disabled={check?.kind === "busy"}
                    onClick={() => onAct("check", sys)}>
              <Icon name="refresh" className="i sm" />{t.checkBtn}
            </button>
          )}
          {sys.state === "real" && (
            <button type="button" className="btn small" data-sys="demo" disabled={busy} onClick={() => onAct("demo", sys)}>
              {t.useDemo}
            </button>
          )}
          {unused ? null : sys.state === "off" ? (
            <button type="button" className="btn small" data-sys="on" disabled={busy} onClick={() => onAct("on", sys)}>
              {t.switchOn}
            </button>
          ) : (
            <button type="button" className="btn small" data-sys="off" disabled={busy} onClick={() => onAct("off", sys)}>
              {t.switchOff}
            </button>
          )}
          {sys.capabilities.some((c) => c.others.length > 0) && (
            <button type="button" className="btn small" data-sys="switch" onClick={() => onAct("switch", sys)}>
              {t.changeSystem}
            </button>
          )}
        </footer>
      )}
    </article>
  );
}
