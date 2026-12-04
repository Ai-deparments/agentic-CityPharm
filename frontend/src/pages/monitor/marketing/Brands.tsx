/* Marketing → Connections → Brands (agentco/apps/pages/services/brands.py): a card per brand — its Instagram account,
   Facebook page and ad account IDs, its competitors and which token each is read with — and, for those who manage
   settings, a brand added, changed or removed here instead of in the company's .env. IDs come back (Meta shows them to
   anyone who manages the account); a token never does: only whether it is saved and whose it is. A token is the
   company's main one (META_SYSTEM_USER_TOKEN, set once on Data → Connections → Meta ads or Instagram, the same for
   every department), one another brand already uses, or the brand's own, pasted in the dialog. "Check" asks Meta, only reading, whether each id and token works and is the brand's own, and what its ads
   and posts lack (agentco read in a process of its own on the server); in the dialog it checks the brand as typed,
   before it is saved. */
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { fill } from "../../../lib/i18n";
import { errorText } from "../bits";
import { DialogError } from "../connections/DialogError";
import { useMonitor } from "../context";
import { CheckLine, type ReadyAnswer, type ReadyBrand } from "./Readiness";
import { marketingTexts, type MarketingTexts } from "./texts";
import type { Brand, BrandAnswer, BrandCheckAnswer, BrandsPage, BrandToken } from "./types";

type TokenField = "ig_token" | "ads_token";

export function BrandsSection({ active, visit, manage, onChanged }: {
  active: boolean;
  visit: number;
  manage: boolean;
  /** A brand saved or removed: the systems' cards read again (their keys changed). */
  onChanged: () => void;
}) {
  const { lang, server, openModal } = useMonitor();
  const m = marketingTexts[lang];
  const [data, setData] = useState<BrandsPage | null>(null);
  const [failed, setFailed] = useState("");
  const loads = useRef(0);

  const load = useCallback(async (): Promise<void> => {
    const mine = ++loads.current;
    try {
      const found = await server.get<BrandsPage>("/api/marketing/brands", lang);
      if (mine !== loads.current) return;
      setData(found);
      setFailed("");
    } catch (err) {
      if (mine === loads.current && !(err instanceof ApiError && err.status === 401)) setFailed(errorText(err));
    }
  }, [server, lang]);

  const reload = useRef(load);
  reload.current = load;
  useEffect(() => {
    if (active) void reload.current();
  }, [active, visit, lang]);

  const changed = useCallback(() => {
    void reload.current();
    onChanged();
  }, [onChanged]);

  const open = (brand: Brand | null) => {
    if (data) openModal(<BrandDialog brand={brand} page={data} onSaved={changed} />);
  };

  return (
    <section id="brands" className="brands">
      <div className="section-title">{m.brandsTitle}</div>
      <p className="page-lead">{m.brandsLead}</p>
      {failed && <div className="hint-box bad" role="alert"><Icon name="alert" className="i sm" /><span>{failed}</span></div>}
      {data && !data.readable && (
        <div className="hint-box bad" data-brands-unreadable><Icon name="alert" className="i sm" /><span>{m.brandsUnreadable}</span></div>
      )}
      {data && data.readable && (
        <>
          {data.brands.length ? (
            <div className="systems">
              {data.brands.map((b) => (
                <BrandCard key={b.key} brand={b} manage={manage} onEdit={() => open(b)} onRemoved={changed} />
              ))}
            </div>
          ) : (
            <p className="note" data-brands-none>
              {fill(m.brandsNone, { ig: data.single.ig_user_id || m.brandsNoneIds })}
            </p>
          )}
          {manage && (
            <div className="brands-add">
              <button type="button" className="btn small primary" id="brand-add" onClick={() => open(null)}>
                <Icon name="adduser" className="i sm" />{m.brandAdd}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

/** What Meta said of one brand, as its main jobs, one under another: can it launch ads (targeting), can it post
 *  (photos, carousels, Reels, Stories), does its Instagram Direct work, are its IDs and tokens in order. Each says yes
 *  or no in one line; "What is missing" opens, under it, only what stops that job and what fixes it (and the
 *  kinds it cannot launch or post); "All checks" shows every line. Nothing opens by itself: the card keeps its size. */
export function BrandCheck({ answer }: { answer: BrandCheckAnswer; foldable?: boolean }) {
  const { lang } = useMonitor();
  const m = marketingTexts[lang];
  const first = (a: ReadyAnswer | undefined) => a?.brands?.[0];
  const failed = [answer.accounts, answer.ads, answer.posts, answer.direct].filter((a) => a?.error);
  const direct = first(answer.direct);
  // a Direct messages campaign runs in Instagram itself (the messages land in its inbox): the AI seller's Direct being
  // connected or not changes nothing for the ad, so the ads' kinds are Meta's alone
  // the competitors are a job of their own (can it see them: Meta's business discovery, as the agents read them), never
  // a fault of the IDs and tokens
  const acc = first(answer.accounts);
  const rival = acc?.checks.find((c) => c.id === "competitors");
  const accounts = acc && { ...acc, checks: acc.checks.filter((c) => c.id !== "competitors"),
    missing: (acc.missing || []).filter((x) => x !== "competitors") };
  if (accounts) accounts.ready = accounts.missing.length === 0 && acc?.ready !== undefined && (acc.ready || (acc.missing || []).every((x) => x === "competitors"));
  const rivals: ReadyBrand | undefined = acc && (rival
    ? { brand: acc.brand, ready: rival.ok === true, missing: rival.ok === false ? ["competitors"] : [], checks: [rival] }
    : { brand: acc.brand, ready: false, missing: [], checks: [] });
  const tasks = ([["ads", first(answer.ads), m.adsChecks, m.goalNames], ["posts", first(answer.posts), m.postChecks, m.formatNames],
    ["competitors", rivals, m.accountChecks, undefined], ["direct", direct, m.directChecks, undefined],
    ["accounts", accounts, m.accountChecks, undefined]] as const).filter(([, b]) => b);
  return (
    <div className="brand-check" data-brand-check>
      {failed.map((a, i) => (
        <div key={i} className="hint-box bad"><Icon name="alert" className="i sm" /><span>{fill(m.readyFailed, { why: a?.error || "" })}</span></div>
      ))}
      {answer.ads?.mode === "mock" && (                        /* each system named for itself: ads, or Instagram */
        <div className="hint-box" data-demo="ads"><Icon name="alert" className="i sm" /><span>{m.readyDemoAds}</span></div>
      )}
      {[answer.accounts, answer.posts, answer.direct].some((a) => a?.mode === "mock") && (
        <div className="hint-box" data-demo="instagram"><Icon name="alert" className="i sm" /><span>{m.readyDemoPosts}</span></div>
      )}
      <ul className="brand-tasks">
        {tasks.map(([id, b, texts, names]) => <Task key={id} id={id} b={b as ReadyBrand} texts={texts} names={names} m={m} />)}
      </ul>
    </div>
  );
}

/** One main job of the brand: yes or no in one line, and under it, on request, what is missing. */
function Task({ id, b, texts, names, m }: {
  id: "ads" | "posts" | "competitors" | "direct" | "accounts"; b: ReadyBrand; texts: Record<string, [string, string]>;
  names: Record<string, string> | undefined; m: MarketingTexts;
}) {
  const [open, setOpen] = useState(false);
  const [all, setAll] = useState(false);
  const needs = { ads: m.adsNeeds, posts: m.postNeeds, competitors: m.accountNeeds, direct: m.directNeeds, accounts: m.accountNeeds }[id];
  // a kind that cannot run: only what stops it alone, said as what to do (what stops every kind is under "Missing"
  // already, and a check's own label would read as if it held)
  const shared = new Set(b.missing || []);
  const kindWhy = (why: string[]) => {
    const own = why.filter((w) => !shared.has(w));
    return own.length ? own.map((w) => needs?.[w] || (texts[w] || [w])[0]).join(" · ") : m.taskKindsAbove;
  };
  const lacking = b.checks.filter((c) => c.ok === false);
  const unknown = b.checks.filter((c) => c.ok === null);
  const kinds = Object.entries(b.goals || {});
  const can = kinds.filter(([, g]) => g.ok === true).map(([k]) => (names || {})[k] || k);
  const cannot = kinds.filter(([, g]) => g.ok === false);
  const rival = id === "competitors" ? b.checks[0] : undefined;      // the competitors: who it sees, who it does not
  const seen = Array.isArray(rival?.found) ? (rival?.found as string[]) : [];
  const state = id === "competitors"
    ? !rival ? "none" : rival.ok === true ? "ok" : rival.ok === false ? (seen.length ? "part" : "bad") : "unk"
    : b.ready ? (cannot.length ? "part" : "ok") : (b.missing || []).length ? "bad" : "unk";
  const head = m.tasks[id][state === "part" && !m.tasks[id].part ? "ok" : state] || m.tasks[id].ok;
  const via = typeof rival?.via === "string" && rival.via ? fill(m.taskVia, { via: rival.via }) : "";
  const sub = id === "competitors"
    ? seen.length ? fill(m.taskSees, { who: seen.map((u) => `@${u}`).join(", ") }) + via : state === "none" ? m.taskNoneHint : ""
    : b.ready && kinds.length ? fill(m.taskCan, { kinds: can.join(", ") || "—" }) : "";
  // a job that is ready has nothing missing: only its full list, on request (a line that is not known and stops
  // nothing, a public link for files made here say, is no reason to say "missing")
  const open_ = state !== "ok" && state !== "none" && lacking.length + unknown.length + cannot.length > 0;
  return (
    <li className={`task ${state}`} data-task={id}>
      <div className="task-head">
        <Icon name={state === "ok" ? "check" : "alert"} className="i" />
        <div className="task-say"><b>{head}</b>{sub && <small>{sub}</small>}</div>
        {state !== "none" && (
          <button type="button" className="btn small" data-task-toggle aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            {open ? m.taskHide : open_ ? m.taskWhat : m.taskAll}<Icon name={open ? "up" : "down"} className="i sm" />
          </button>
        )}
      </div>
      {open && (
        <div className="task-body" data-task-body>
          {open_ && lacking.length > 0 && <p className="task-lead">{m.taskMissing}</p>}
          {open_ && lacking.length > 0 && <ul className="ready-list">{lacking.map((c) => <CheckLine key={c.id} c={c} texts={texts} m={m} problem needs={needs} />)}</ul>}
          {open_ && cannot.length > 0 && <p className="task-lead">{m.taskKindsNot}</p>}
          {open_ && cannot.length > 0 && (
            <ul className="ready-list">
              {cannot.map(([k, g]) => (
                <li key={k} className="no" data-kind={k}>
                  <Icon name="alert" className="i sm" />
                  <span>{(names || {})[k] || k}<small>{kindWhy(g.why)}</small></span>
                </li>
              ))}
            </ul>
          )}
          {open_ && unknown.length > 0 && <p className="task-lead">{m.taskUnknown}</p>}
          {open_ && unknown.length > 0 && <ul className="ready-list">{unknown.map((c) => <CheckLine key={c.id} c={c} texts={texts} m={m} />)}</ul>}
          {open_ && (
            <button type="button" className="btn small" data-task-all aria-expanded={all} onClick={() => setAll((a) => !a)}>
              {all ? m.taskAllHide : m.taskAll}
            </button>
          )}
          {(all || !open_) && <ul className="ready-list">{b.checks.map((c) => <CheckLine key={c.id} c={c} texts={texts} m={m} />)}</ul>}
        </div>
      )}
    </li>
  );
}

function tokenLabel(t: BrandToken, field: TokenField, m: MarketingTexts): string {
  const what = field === "ig_token" ? m.fIgToken : m.fAdsToken;
  const whose = t.kind === "main" ? fill(m.tokMain, { var: t.var }) : t.kind === "own" ? m.tokOwn : t.var;
  return `${what}: ${whose} · ${t.set ? m.tokenSaved : m.tokenMissing}`;
}

function BrandCard({ brand, manage, onEdit, onRemoved }: {
  brand: Brand;
  manage: boolean;
  onEdit: () => void;
  onRemoved: () => void;
}) {
  const { lang, server, toast } = useMonitor();
  const m = marketingTexts[lang];
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);
  const [checked, setChecked] = useState<BrandCheckAnswer | null>(null);
  // which IDs are filled in (never the numbers themselves): ✓ given, ✗ not filled; Business is optional
  const ids: [string, string, boolean][] = [[m.chipIg, brand.ig_user_id, true], [m.chipPage, brand.page_id, true],
    [m.chipAds, brand.ad_account_id, true], [m.chipBusiness, brand.business_id || "", false]];
  const tokens: [TokenField, BrandToken][] = [["ig_token", brand.ig_token]];
  if (brand.ad_account_id) tokens.push(["ads_token", brand.ads_token]);
  const ok = Boolean(brand.ig_user_id || brand.ad_account_id) && tokens.every(([, t]) => t.set);

  const remove = async () => {
    setBusy(true);
    setError("");
    try {
      const done = await server.post<BrandAnswer>("/api/marketing/brands/remove", { key: brand.key }, lang);
      toast(fill(m.brandRemoved, { name: done.name }) + (done.restarted ? m.restarted : m.restartNeeded));
      onRemoved();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };

  const check = async () => {
    setChecking(true);
    setError("");
    try {
      setChecked(await server.post<BrandCheckAnswer>("/api/marketing/brands/check", { brand: brand.key }, lang));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setChecking(false);
    }
  };

  return (
    <article className={`sys st-${ok ? "real" : "keys"}`} data-brand-key={brand.key}>
      <header>
        <span className="sys-ico"><Icon name="camera" /></span>
        <div className="sys-name"><b>{brand.name}</b><small>{brand.instagram ? `@${brand.instagram}` : brand.key}</small></div>
      </header>
      <div className="sys-body">
        <div className="keys">
          {ids.map(([label, value, needed]) => (
            <span key={label} className={`key ${value ? "ok" : needed ? "no" : "unset"}`} data-id-of={label}>
              <Icon name={value ? "check" : "close"} className="i sm" />{value ? label : `${label} · ${m.brandsNoneIds}`}
            </span>
          ))}
        </div>
        <div className="keys">
          {tokens.map(([field, t]) => (
            <span key={field} className={`key ${t.set ? "ok" : "no"}`} data-token={field} title={t.var}>
              <Icon name={t.set ? "shield" : "alert"} className="i sm" />{tokenLabel(t, field, m)}
            </span>
          ))}
        </div>
        {brand.seller_ai === false && <div className="note" data-seller-off>{m.sellerOff}</div>}
        {brand.competitors.length > 0 && (
          <div className="note" data-rivals>
            {fill(m.rivalsCount, { n: brand.competitors.length })}: {brand.competitors.map((u) => `@${u}`).join(", ")}
          </div>
        )}
        {/* the buttons under the brand's lines, above its check: opening the check's details never moves them */}
        <div className="sys-actions brand-actions">
          <button type="button" className="btn small" data-brand-check-run disabled={checking} onClick={() => void check()}>
            <Icon name="refresh" className="i sm" />{checking ? m.brandChecking : m.brandCheck}
          </button>
        {manage && (
          <>
            <button type="button" className="btn small primary" data-brand-edit onClick={onEdit} disabled={busy}>
              <Icon name="key" className="i sm" />{m.brandEdit}
            </button>
            {asking ? (
              <>
                <button type="button" className="btn small danger" disabled={busy} onClick={() => void remove()}>{m.brandRemoveSure}</button>
                <button type="button" className="btn small" disabled={busy} onClick={() => setAsking(false)}>{m.brandKeep}</button>
              </>
            ) : (
              <button type="button" className="btn small" data-brand-remove onClick={() => setAsking(true)}>
                <Icon name="trash" className="i sm" />{m.brandRemove}
              </button>
            )}
          </>
        )}
        </div>
        {error && <div className="hint-box bad" role="alert"><Icon name="alert" className="i sm" /><span>{error}</span></div>}
        {asking && <div className="hint-box"><Icon name="alert" className="i sm" /><span>{fill(m.brandRemoveAsk, { name: brand.name })}</span></div>}
        {checked && <BrandCheck answer={checked} foldable />}
      </div>
    </article>
  );
}

/** The token a brand uses now, as the dialog's choice: "main", "own" or another brand's token's .env name. */
function choiceOf(t: BrandToken | undefined, mainSet: boolean, field: TokenField): string {
  if (!t) return field === "ig_token" && !mainSet ? "own" : "main";
  return t.kind === "main" ? "main" : t.kind === "own" ? "own" : t.var;
}

function TokenChoice({ field, brand, page, choice, onChoice, value, onValue }: {
  field: TokenField;
  brand: Brand | null;
  page: BrandsPage;
  choice: string;
  onChoice: (v: string) => void;
  value: string;
  onValue: (v: string) => void;
}) {
  const { lang } = useMonitor();
  const m = marketingTexts[lang];
  const [shown, setShown] = useState(false);
  const mine = brand?.[field];
  const kind = field === "ig_token" ? /^IG_TOKEN_/ : /^META_ADS_TOKEN/;     // an Instagram token, or an ads token
  const shared = page.tokens.filter((t) => (kind.test(t.var) && (t.brands.length === 0 || t.brands.some((b) => b !== brand?.name)))
    || (mine?.kind === "shared" && mine.var === t.var));
  const ownSaved = mine?.kind === "own" && mine.set;
  const id = `brand-${field}`;
  return (
    <div className="field-row">
      <label htmlFor={`${id}-use`}>{field === "ig_token" ? m.fIgToken : m.fAdsToken}</label>
      <select className="input" id={`${id}-use`} value={choice} onChange={(e) => onChoice(e.target.value)}>
        <option value="main">{fill(page.main.set ? m.tokMain : m.tokMainUnset, { var: page.main.var })}</option>
        <option value="own">{m.tokOwn}</option>
        {shared.map((t) => (
          <option key={t.var} value={t.var}>{t.brands.length === 0 ? fill(m.tokCompany, { var: t.var })
            : fill(m.tokShared, { var: t.var, brands: t.brands.filter((b) => b !== brand?.name).join(", ") || "—" })}</option>
        ))}
      </select>
      {choice === "own" && (
        <span className="input-wrap">
          <Icon name="shield" />
          <input className="input" id={id} type={shown ? "text" : "password"} value={value} autoComplete="new-password"
                 spellCheck={false} autoCapitalize="off" placeholder={ownSaved ? m.tokPasteSet : m.tokPaste}
                 onChange={(e) => onValue(e.target.value)} />
          <button type="button" className={shown ? "reveal on" : "reveal"} aria-label="show" onClick={() => setShown((v) => !v)}>
            <Icon name="eye" className="i sm" />
          </button>
        </span>
      )}
      <small className="hint">{choice === "main" ? m.tokMainNote : m.tokWhere}</small>
    </div>
  );
}

export function BrandDialog({ brand, page, onSaved }: { brand: Brand | null; page: BrandsPage; onSaved: () => void }) {
  const { lang, server, toast, closeModal } = useMonitor();
  const m = marketingTexts[lang];
  const [form, setForm] = useState({
    name: brand?.name || "", instagram: brand?.instagram || "", ig_user_id: brand?.ig_user_id || "",
    page_id: brand?.page_id || "", ad_account_id: brand?.ad_account_id || "", business_id: brand?.business_id || "",
    competitors: (brand?.competitors || []).join(", "), amo_sources: (brand?.amo_sources || []).join(", "),
  });
  const [sellerAi, setSellerAi] = useState(brand ? brand.seller_ai !== false : true);
  const [use, setUse] = useState<Record<TokenField, string>>({
    ig_token: choiceOf(brand?.ig_token, page.main.set, "ig_token"), ads_token: choiceOf(brand?.ads_token, page.main.set, "ads_token"),
  });
  const [values, setValues] = useState<Record<TokenField, string>>({ ig_token: "", ads_token: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [checked, setChecked] = useState<BrandCheckAnswer | null>(null);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((old) => ({ ...old, [k]: e.target.value }));
  const renamed = Boolean(brand) && form.name.trim() !== brand?.name;

  const token = (f: TokenField) => ({ use: use[f], ...(use[f] === "own" && values[f].trim() ? { value: values[f].trim() } : {}) });
  const typed = () => ({ was: brand?.key || "", ...form, seller_ai: sellerAi, ig_token: token("ig_token"),
                          ads_token: token("ads_token") });

  /** The brand as typed, checked with Meta before it is saved: nothing is written. */
  async function tryIt() {
    setBusy(true);
    setError(null);
    try {
      const answer = await server.post<BrandCheckAnswer>("/api/marketing/brands/try", typed(), lang);
      if (alive.current) setChecked(answer);
    } catch (err) {
      if (alive.current) setError(errorText(err));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const done = await server.post<BrandAnswer>("/api/marketing/brands/save", typed(), lang);
      if (alive.current) closeModal();
      toast(fill(m.brandSaved, { name: done.name }) + (done.restarted ? m.restarted : m.restartNeeded));
      onSaved();
    } catch (err) {
      if (alive.current) setError(errorText(err));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  const field = (k: keyof typeof form, label: string, where: string, example = "") => (
    <label className="field-row" htmlFor={`brand-${k}`}>
      <span>{label}</span>
      <input className="input" id={`brand-${k}`} value={form[k]} onChange={set(k)} spellCheck={false} autoComplete="off"
             autoCapitalize="off" placeholder={example} inputMode={k.endsWith("_id") ? "numeric" : undefined} />
      {where && <small className="hint">{where}</small>}
    </label>
  );

  return (
    <>
      <h3>{brand ? fill(m.brandEditTitle, { name: brand.name }) : m.brandAddTitle}</h3>
      <p className="lead">{m.brandFormLead}</p>
      <DialogError error={error} />
      <form onSubmit={submit} id="brand-form">
        {field("name", m.fName, renamed ? m.fNameChange : m.fNameHint, "Aurora")}
        {field("instagram", m.fInstagram, "", "brand_official")}
        {field("ig_user_id", m.fIgUserId, m.fIgUserIdWhere, "17841400000000000")}
        {field("page_id", m.fPageId, m.fPageIdWhere, "100000000000000")}
        {field("ad_account_id", m.fAdAccount, m.fAdAccountWhere, "act_1000000000000")}
        {field("business_id", m.fBusinessId, m.fBusinessIdWhere)}
        {field("competitors", m.fCompetitors, m.fCompetitorsHint, "rival_one, rival.two")}
        <label className="field-row" htmlFor="brand-seller-ai">
          <span>{m.fSellerAi}</span>
          <span>
            <input type="checkbox" id="brand-seller-ai" checked={sellerAi} onChange={(e) => setSellerAi(e.target.checked)} />{" "}
            {sellerAi ? m.fSellerAiOn : m.fSellerAiOff}
          </span>
          <small className="hint">{m.fSellerAiHint}</small>
        </label>
        {field("amo_sources", m.fAmoSources, m.fAmoSourcesHint, "https://….amocrm.ru/leads/detail/12345")}
        <TokenChoice field="ig_token" brand={brand} page={page} choice={use.ig_token}
                     onChoice={(v) => setUse((o) => ({ ...o, ig_token: v }))}
                     value={values.ig_token} onValue={(v) => setValues((o) => ({ ...o, ig_token: v }))} />
        {form.ad_account_id.trim() && (
          <TokenChoice field="ads_token" brand={brand} page={page} choice={use.ads_token}
                       onChoice={(v) => setUse((o) => ({ ...o, ads_token: v }))}
                       value={values.ads_token} onValue={(v) => setValues((o) => ({ ...o, ads_token: v }))} />
        )}
        {checked && <BrandCheck answer={checked} />}
        <div className="actions">
          <button type="button" className="btn" onClick={closeModal}>{m.brandKeep}</button>
          <button type="button" className="btn" id="brand-try" disabled={busy || !form.name.trim()} onClick={() => void tryIt()}>
            <Icon name="refresh" className="i sm" />{busy && !checked ? m.brandChecking : m.brandCheck}
          </button>
          <button type="submit" className="btn primary" disabled={busy || !form.name.trim()}>{busy ? m.brandSaving : m.brandSave}</button>
        </div>
      </form>
    </>
  );
}
