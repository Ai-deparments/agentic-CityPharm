/* Marketing → Connections → Readiness (marketing.view; agentco/apps/pages/views/marketing.py readiness): each brand's
   ids and tokens (social:account_check: working, its own), what it lacks to launch ads (ads:readiness) and to post on
   Instagram (social:publish_readiness), one card per brand with the three lists — each check met, missing (with what fixes it) or not told by Meta. Opening shows the last check;
   "Check" asks Meta again, only reading, in a process of its own on the server (agentco read). */
import { useEffect, useState } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { isoTime } from "../connections/SystemCard";
import { useMonitor } from "../context";
import { marketingTexts, type MarketingTexts } from "./texts";

export interface ReadyCheck {
  id: string;
  ok: boolean | null;
  [detail: string]: unknown;
}

export interface ReadyBrand {
  brand: string;
  instagram?: string;
  ready: boolean;
  missing?: string[];
  checks: ReadyCheck[];
  goals?: Record<string, { ok: boolean | null; why: string[] }>;
}

export interface ReadyAnswer {
  mode?: string;
  brands?: ReadyBrand[];
  error?: string;
  code?: string;
}

/** GET /api/marketing/readiness, POST /api/marketing/readiness/check */
export interface ReadinessPage {
  checked_at: string | null;
  accounts?: ReadyAnswer;
  direct?: ReadyAnswer;
  ads?: ReadyAnswer;
  posts?: ReadyAnswer;
}

/** A check's details as the texts' {placeholders}: lists joined, nothing else but strings and numbers. */
function vars(c: ReadyCheck, m: MarketingTexts): Record<string, string | number> {
  const out: Record<string, string | number> = {};
  for (const [k, v] of Object.entries(c)) {
    if (Array.isArray(v)) out[k] = v.join(", ");
    else if (typeof v === "string" || typeof v === "number") out[k] = v;
  }
  if (out.expires === "never") out.expires = m.neverExpires;
  return out;
}

/** A text filled with what the check told; a detail it did not tell leaves no trace ("· {who}", "({currency})", "@{x}"). */
function say(text: string, v: Record<string, string | number>): string {
  return fill(text, v).replace(/\s*(?:·\s*)?[@(]?\{\w+\}\)?/g, "").trim();
}

/** One check: ✓ its label; ✗ its label, what fixes it and Meta's words; ? why it is not known. */
export function CheckLine({ c, texts, m, problem = false, needs }: {
  c: ReadyCheck; texts: Record<string, [string, string]>; m: MarketingTexts;
  /** What to do, as a command ("Link …", "… ulang"), under a missing line. */
  needs?: Record<string, string>;
  /** In a job's "what is missing": the problem and its fix first, what is needed under it (never the need alone, which
   *  reads as if it held). */
  problem?: boolean;
}) {
  const [label, fix] = texts[c.id] || [c.id, ""];
  const v = vars(c, m);
  const state = c.ok === true ? "ok" : c.ok === false ? "no" : "unk";
  if (problem && c.ok === false && fix) {
    return (
      <li className="no" data-check={c.id}>
        <Icon name="alert" className="i sm" />
        <span>
          {say(fix, v)}
          <small className="task-need">{needs?.[c.id] ? say(needs[c.id], v) : fill(m.taskNeeds, { what: say(label, v) })}</small>
          {typeof c.error === "string" && c.error !== "not set" && <small className="ready-error">{c.error}</small>}
        </span>
      </li>
    );
  }
  return (
    <li className={state} data-check={c.id}>
      <Icon name={c.ok === true ? "check" : "alert"} className="i sm" />
      <span>
        {say(label, v)}
        {c.ok === false && fix && <small>{say(fix, v)}</small>}
        {c.ok === false && typeof c.error === "string" && c.error !== "not set" && <small className="ready-error">{c.error}</small>}
        {c.ok === null && <small>{c.limited ? m.readyLimited : typeof c.needs === "string" ? fill(m.readyNeeds, { needs: c.needs })
          : `${m.readyUnknown}${typeof c.error === "string" ? `: ${c.error}` : ""}`}</small>}
      </span>
    </li>
  );
}

export function Group({ title, brand, texts, m, id, kindsTitle, kindNames }: {
  title: string; brand: ReadyBrand | undefined; texts: Record<string, [string, string]>; m: MarketingTexts; id: string;
  /** The kinds list: campaigns for ads (default), formats for posts. */
  kindsTitle?: string; kindNames?: Record<string, string>;
}) {
  if (!brand) return null;
  const missing = brand.missing || [];
  return (
    <div className="ready-group" data-group={id}>
      <div className="ready-head">
        <b>{title}</b>
        <span className={`src ${brand.ready ? "real" : missing.length ? "err" : "demo"}`}>
          {brand.ready ? m.readyYes : missing.length ? fill(m.readyNo, { n: missing.length }) : m.readyUnchecked}
        </span>
      </div>
      <ul className="ready-list">
        {brand.checks.map((c) => <CheckLine key={c.id} c={c} texts={texts} m={m} />)}
      </ul>
      {brand.goals && (
        <div className="ready-goals" data-goals>
          <small>{kindsTitle || m.readyGoals}</small>
          <div>
            {Object.entries(brand.goals).map(([goal, g]) => (
              <span key={goal} className={`chip ${g.ok === true ? "ok" : g.ok === false ? "no" : "unk"}`} data-goal={goal}
                    title={g.why.map((w) => (texts[w] || [w])[0]).join(" · ")}>
                {g.ok === true ? "✓" : g.ok === false ? "✗" : "?"} {(kindNames || m.goalNames)[goal] || goal}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export function Readiness({ active, visit }: { active: boolean; visit: number }) {
  const { lang, server, toast, f } = useMonitor();
  const m = marketingTexts[lang];
  const [data, setData] = useState<ReadinessPage | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {                                       // every visit: the last check (Meta is not asked)
    if (!active) return;
    server.get<ReadinessPage>("/api/marketing/readiness", lang).then(setData).catch(() => setData({ checked_at: null }));
  }, [active, visit, server, lang]);

  const check = async () => {
    setBusy(true);
    try {
      setData(await server.post<ReadinessPage>("/api/marketing/readiness/check", {}, lang));
    } catch (err) {
      toast(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const accounts = data?.accounts?.brands || [];
  const ads = data?.ads?.brands || [];
  const posts = data?.posts?.brands || [];
  const direct = data?.direct?.brands || [];
  const names = [...new Set([...accounts, ...ads, ...posts, ...direct].map((b) => b.brand))];
  return (
    <section id="readiness">
      <div className="section-title">{m.readyTitle}</div>
      <p className="page-lead">{m.readyLead}</p>
      <div className="ready-bar">
        <button type="button" className="btn small primary" id="ready-check" disabled={busy} onClick={() => void check()}>
          <Icon name="refresh" className="i sm" />{busy ? m.readyChecking : m.readyCheck}
        </button>
        <span className="note">{data?.checked_at ? fill(m.readyAt, { ago: f.ago(isoTime(data.checked_at)) }) : m.readyNever}</span>
      </div>
      {data?.checked_at && (
        <>
          {data.ads?.mode === "mock" && <div className="hint-box"><Icon name="alert" className="i sm" /><span>{m.readyDemoAds}</span></div>}
          {data.posts?.mode === "mock" && <div className="hint-box"><Icon name="alert" className="i sm" /><span>{m.readyDemoPosts}</span></div>}
          {[data.accounts, data.ads, data.posts, data.direct].filter((a) => a?.error).map((a, i) => (
            <div key={i} className="hint-box bad"><Icon name="alert" className="i sm" /><span>{fill(m.readyFailed, { why: a?.error || "" })}</span></div>
          ))}
          <div className="systems ready-brands">
            {names.map((name) => {
              const c = accounts.find((b) => b.brand === name);
              const a = ads.find((b) => b.brand === name);
              const p = posts.find((b) => b.brand === name);
              const d = direct.find((b) => b.brand === name);
              const ig = c?.instagram || a?.instagram || p?.instagram;
              const all = (!c || c.ready) && Boolean(a?.ready) && Boolean(p?.ready);
              return (
                <article key={name || "-"} className={`sys st-${all ? "real" : "keys"}`} data-brand={name}>
                  <header>
                    <span className="sys-ico"><Icon name="insights" /></span>
                    <div className="sys-name"><b>{name || m.readyCompany}</b><small>{ig ? `@${ig}` : ""}</small></div>
                  </header>
                  <div className="sys-body ready-cols">
                    <Group id="accounts" title={m.checkAccounts} brand={c} texts={m.accountChecks} m={m} />
                    <Group id="ads" title={m.readyAds} brand={a} texts={m.adsChecks} m={m} />
                    <Group id="posts" title={m.readyPosts} brand={p} texts={m.postChecks} m={m}
                           kindsTitle={m.readyFormats} kindNames={m.formatNames} />
                    <Group id="direct" title={m.readyDirect} brand={d} texts={m.directChecks} m={m} />
                  </div>
                </article>
              );
            })}
          </div>
          <p className="note">{m.readyKinds}</p>
        </>
      )}
    </section>
  );
}
