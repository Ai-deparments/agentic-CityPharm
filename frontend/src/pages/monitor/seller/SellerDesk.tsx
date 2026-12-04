/* Marketing → Messages (#marketing-messages; seller.view; agentco/apps/pages/services/seller.py, docs/seller-desk.md):
   the seller desk. Every Telegram and Instagram conversation of the company's seller, laid out as the sales panel the
   seller had before (the list, the conversation, the customer's card), with the leads (from ads and from chats).
   Staff answer from here (seller.answer), take a customer from the AI and give them back; one settings button on top
   holds each channel's AI switch, test mode and the wait before answering (seller.manage). The list and the open
   conversation are read again every 4 seconds while the page is shown. The Status tab, the handoffs' list, the leads'
   status tabs (the owner, 2026-11-17) and the Demand tab (2026-11-21) were taken away. */
import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ApiError } from "../../../lib/api";
import { fill } from "../../../lib/i18n";
import { Icon } from "../../../components/Icon";
import { LoadingPanel } from "../bits";
import { DialogForm, InputRow } from "../Modal";
import { ListTable, type Column } from "../ListTable";
import { useMonitor, type ViewProps } from "../context";
import { EmojiPicker } from "./EmojiPicker";
import { Lightbox } from "./Lightbox";
import { sellerTexts, type SellerTexts } from "./texts";
import type { LeadNotify } from "./types";
import type {
  Account, AiState, Channel, ChatChannel, Conversation, ConvItem, ConvList, Customer, Event, Health, Heat, Item, Line, OrderKind,
  OrderRow, OrderStatus, OrdersPage, Overview, SendDone, Stage, Tester, Testing,
} from "./types";
import "./seller.css";

type Tab = "chats" | "orders";
const TABS: readonly Tab[] = ["chats", "orders"];        // no Status tab (the owner, 2026-11-17), no Demand tab (2026-11-21)
const TAB_KEY = "agentco-seller-tab";
const ACTS_KEY = "agentco-seller-acts";
const ACCOUNT_KEY = "agentco-seller-account";
const ORDERS_BRAND_KEY = "agentco-seller-orders-brand";
const SHEET_KEY = "agentco-seller-leads-sheet";
type Sheet = "ads" | "chats";   // the leads' columns: a lead form's (every lead from an ad), else a chat's
/** The leads' sheets as Excel's tabs (Reklama, Suhbat; the owner, 2026-11-15), shown only while there are leads from
 *  ads and from chats both: leads of one kind are one list (the owner, 2026-11-21). */
const SHEETS: readonly Sheet[] = ["ads", "chats"];
const POLL_MS = 4000;
const STUCK_MS = 3 * 60_000;                 // the seller is on but has not answered for 3 minutes: something is wrong

/* ------------------------------------------------------------------ small helpers */
function stored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* remembered for this visit only */
  }
}

interface Clock { tz: string; offset: number }

function useFmt(clock: Clock) {
  return useMemo(() => {
    const zone = clock.tz || undefined;
    const time = new Intl.DateTimeFormat("ru-RU", { timeZone: zone, hour: "2-digit", minute: "2-digit" });
    const date = new Intl.DateTimeFormat("ru-RU", { timeZone: zone, day: "2-digit", month: "2-digit", year: "2-digit" });
    const dayMonth = new Intl.DateTimeFormat("ru-RU", { timeZone: zone, day: "2-digit", month: "2-digit" });
    // "2026-11-14 21:40": sorts as text and reads in Excel
    const stamp = new Intl.DateTimeFormat("sv-SE", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
    const t = (ms: number | null | undefined) => (ms ? time.format(new Date(ms)) : "");
    const d = (ms: number | null | undefined) => (ms ? date.format(new Date(ms)) : "");
    const now = () => Date.now() + clock.offset;
    // a line's time: today's as 19:26, an older one with its day (14.11 19:26), so a line scrolled away from its day's
    // heading is never read as today's (the owner read a Saturday's «Dushanba kuni» as said on a Tuesday, 2026-11-18)
    const when = (ms: number | null | undefined) => (!ms ? "" : d(ms) === d(now()) ? t(ms) : `${dayMonth.format(new Date(ms))} ${t(ms)}`);
    return { t, d, when, dt: (ms: number | null | undefined) => (ms ? `${d(ms)} ${t(ms)}` : ""), now,
             iso: (ms: number | null | undefined) => (ms ? stamp.format(new Date(ms)) : ""),
             sameDay: (a: number, b: number) => d(a) === d(b) };
  }, [clock.tz, clock.offset]);
}
type Fmt = ReturnType<typeof useFmt>;

function ago(s: SellerTexts, ms: number): string {
  const m = Math.max(0, Math.round(ms / 60000));
  return m < 60 ? fill(s.agoMin, { n: m }) : m < 1440 ? fill(s.agoHour, { n: Math.floor(m / 60) }) : fill(s.agoDay, { n: Math.floor(m / 1440) });
}

function initials(name: string): string {
  return (name || "?").replace(/[@·]/g, " ").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
}

function nameOf(s: SellerTexts, name: string, channel: Channel): string {
  return name || (channel === "tg" || channel === "tga" ? s.tgCustomer : channel === "amo" ? s.amoCustomer : channel === "form" ? s.formCustomer : s.igCustomer);
}

function codeText(s: SellerTexts, code: string | undefined, vars: Record<string, string | number> = {}): string {
  const text = (code && s.codes[code]) || code || "";
  return fill(text, { detail: "", ...vars }).replace(/\s*\(\)/, "");
}

function errText(s: SellerTexts, err: unknown): string {
  if (err instanceof ApiError) return codeText(s, err.code || "") || err.message;
  return err instanceof Error ? err.message : String(err);
}

function sourceText(s: SellerTexts, src: string): string {
  if (!src || src === "organic") return s.srcOrganic;
  if (src.startsWith("ad:")) {
    const title = src.split(" · ")[1];
    return title ? `${s.srcAd}: ${title}` : `${s.srcAd} #${src.slice(3).split(" ")[0]}`;
  }
  if (src.startsWith("link:")) return fill(s.srcLink, { ref: src.slice(5) });
  if (src.startsWith("story:")) return s.srcStory;
  if (src.startsWith("post:")) return s.srcPost;
  if (src.startsWith("tg:")) return fill(s.srcTg, { ref: src.slice(3) });
  if (src === "amo" || src.startsWith("amo:")) return src.length > 4 ? fill(s.srcAmo, { via: src.slice(4) }) : "amoCRM";
  if (src.startsWith("form:")) {                     // form:<form> · <campaign or organic> · <ad> · #<id> (seller/forms.py)
    const [form, campaign, ad] = formParts(src);
    return [fill(s.srcForm, { form }), campaign === "organic" ? s.srcFormOrganic : campaign && fill(s.srcFormCampaign, { c: campaign }),
      ad && fill(s.srcFormAd, { a: ad })].filter(Boolean).join(" · ");
  }
  return src;
}

const PRICE = /(\d{1,3}(?:[  .,]\d{3})+(?:[.,]\d{1,2})?\s?(?:so[‘’ʻ'`]?m\b|сум)|\d+(?:[.,]\d{1,2})?\s?(?:so[‘’ʻ'`]?m\b|сум))/gi;

/** The seller's and staff's text with prices in bold (as the sales panel showed them). */
function Rich({ text }: { text: string }) {
  const parts = text.split(PRICE);
  return <>{parts.map((p, i) => (i % 2 ? <b key={i} className="sd-price">{p}</b> : p))}</>;
}

function Brand({ channel }: { channel: Channel }) {
  if (channel === "tg") return <span className="sd-brand tg" aria-hidden="true"><Icon name="telegram" /></span>;
  if (channel === "tga") return <span className="sd-brand tg tga" aria-hidden="true"><Icon name="telegram" /></span>;
  if (channel === "form") {
    return (
      <span className="sd-brand form" aria-hidden="true">
        <svg viewBox="0 0 24 24" className="i" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
          <rect x="5" y="3.5" width="14" height="17" rx="2.5" /><path d="M8.5 8.5h7M8.5 12h7M8.5 15.5h4" />
        </svg>
      </span>
    );
  }
  if (channel === "amo") {
    return (
      <span className="sd-brand amo" aria-hidden="true">
        <svg viewBox="0 0 24 24" className="i" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round">
          <path d="M5 5.5h14v10H11l-4.5 3.5v-3.5H5z" /><path d="M8.5 10.5h7" strokeLinecap="round" />
        </svg>
      </span>
    );
  }
  return (
    <span className="sd-brand ig" aria-hidden="true">
      <svg viewBox="0 0 24 24" className="i" fill="none" stroke="currentColor" strokeWidth="2.2">
        <rect x="4.5" y="4.5" width="15" height="15" rx="4.5" /><circle cx="12" cy="12" r="3.4" /><circle cx="16.6" cy="7.4" r="1" fill="currentColor" stroke="none" />
      </svg>
    </span>
  );
}

function Avatar({ name, channel, big }: { name: string; channel: Channel; big?: boolean }) {
  return <span className={`sd-ava${big ? " lg" : ""}`}>{initials(name)}<span className="sd-ava-ch"><Brand channel={channel} /></span></span>;
}

const chName = (ch: Channel, s?: SellerTexts) => (ch === "tga" ? (s ? s.top.tga : "Telegram") : ch === "tg" ? "Telegram"
  : ch === "amo" ? "amoCRM" : ch === "form" ? "Meta" : "Instagram");

/** The channels a page shows: Telegram and Instagram always, the company's Telegram account and amoCRM's chats once
 *  the company connected them. */
function channelsOf(h?: Health): ChatChannel[] {
  return ["tg", ...(h?.telegram_account && h.telegram_account.state !== "off" ? ["tga" as const] : []), "ig",
          ...(h?.amocrm && h.amocrm.state !== "off" ? ["amo" as const] : [])];
}

/** The account a conversation belongs to: "tg", "ig:<brand>" or "amo". */
const acctOf = (c: ConvItem) => (c.channel === "ig" ? `ig:${c.brand}` : c.channel);

/* ------------------------------------------------------------------ the view */
export function SellerDesk({ active, visit }: ViewProps) {
  const { server, lang, problem } = useMonitor();
  const s = sellerTexts[lang];
  const [tab, setTab] = useState<Tab>(() => (TABS as readonly string[]).includes(stored(TAB_KEY) || "") ? (stored(TAB_KEY) as Tab) : "chats");
  const [ov, setOv] = useState<Overview | null>(null);
  const [ai, setAi] = useState<AiState | null>(null);
  const [clock, setClock] = useState<Clock>({ tz: "", offset: 0 });
  const fmt = useFmt(clock);

  const loadOverview = useCallback(() => {
    server.get<Overview>("/api/seller/overview", lang).then((o) => {
      setOv(o);
      setAi(o.ai);
      setClock({ tz: o.tz, offset: o.now - Date.now() });
      problem("marketing-messages", null);
    }, (err: unknown) => {
      if (!(err instanceof ApiError && err.status === 401)) problem("marketing-messages", err);
    });
  }, [server, lang, problem]);

  useEffect(() => {
    if (!active) return;
    loadOverview();
    const id = window.setInterval(() => { if (!document.hidden) loadOverview(); }, 120_000);
    return () => window.clearInterval(id);
  }, [active, visit, loadOverview]);

  const choose = (t: Tab) => {
    setTab(t);
    store(TAB_KEY, t);
  };
  const waiting = ov ? (ov.waiting.tg || 0) + (ov.waiting.tga || 0) + (ov.waiting.ig || 0) : 0;
  const open = ov ? Object.values(ov.orders_open).reduce((a, b) => a + (b || 0), 0) : 0;
  const hasOrders = !ov?.kinds || ov.kinds.includes("order");      // a company that never had an order: only leads
  return (
    <div id="marketing-messages-page" className="sd-page">
      <div className="sd-head">
        <div className="sd-tabs" role="tablist">
          {TABS.map((t) => (
            <button key={t} type="button" role="tab" id={`sd-tab-${t}`} aria-selected={tab === t} className={tab === t ? "on" : undefined}
                    onClick={() => choose(t)}>
              {t === "orders" && !hasOrders ? s.leadsTab : s.tabs[t]}
              {t === "chats" && waiting > 0 && <span className="sd-badge">{waiting}</span>}
              {t === "orders" && open > 0 && <span className="sd-badge muted">{open}</span>}
            </button>
          ))}
        </div>
        {ov && <TopStatus ov={ov} ai={ai || ov.ai} setAi={setAi} s={s}
                          onTesting={(t) => setOv((o) => (o ? { ...o, testing: t, live: !t.on } : o))} />}
      </div>
      {!ov ? <LoadingPanel /> : (
        <>
          {tab === "chats" && <Inbox active={active} ov={ov} ai={ai || ov.ai} setAi={setAi} setClock={setClock} fmt={fmt} s={s} />}
          {tab === "orders" && <Orders active={active} fmt={fmt} s={s} hasOrders={hasOrders} openChat={() => choose("chats")} />}
        </>
      )}
    </div>
  );
}

/** Channels and testing (the owner, 2026-11-21): each channel's AI seller switched on or off, and at the bottom test
 *  mode — while it is on only the testers added here get the seller's answers (on Telegram, the bot and the account: a
 *  Telegram id or @username; on Instagram: an Instagram id or @username; the server's SELLER_TESTERS count too). */
export function ChannelsPanel({ ov, ai: first, s, onAi, onTesting }: {
  ov: Overview; ai: AiState; s: SellerTexts; onAi: (a: AiState) => void; onTesting: (t: Testing) => void;
}) {
  const { server, lang, toast, can, closeModal } = useMonitor();
  const p = s.panel;
  const manage = can("seller.manage");
  const [ai, setAi] = useState(first);
  const [t, setT] = useState<Testing>(ov.testing ?? { on: !ov.live, from: "env", by: null, at: null, testers: [], env_testers: 0 });
  const [scope, setScope] = useState<Tester["scope"]>("instagram");
  const [who, setWho] = useState("");
  const [busy, setBusy] = useState("");
  const shown = channelsOf(ov.health);
  const run = async <T,>(key: string, fn: () => Promise<T>): Promise<T | null> => {
    setBusy(key);
    try {
      return await fn();
    } catch (err) {
      toast(errText(s, err));
      return null;
    } finally {
      setBusy("");
    }
  };
  const flip = async (c: ChatChannel) => {
    const on = Boolean(ai[c]?.off);
    if (!on && !window.confirm(fill(s.aiStopAsk, { where: chName(c, s) }))) return;
    const r = await run(c, () => server.post<{ ai: AiState }>("/api/seller/ai", { channel: c, on }, lang));
    if (r) {
      setAi(r.ai);
      onAi(r.ai);
      toast(fill(on ? s.aiStarted : s.aiStopped, { where: chName(c, s) }));
    }
  };
  const changed = (next: Testing) => {
    setT(next);
    onTesting(next);
  };
  const testing = async (on: boolean) => {
    if (!on && !window.confirm(p.testAsk)) return;
    const r = await run("test", () => server.post<{ testing: Testing; ai?: AiState }>("/api/seller/testing", { on }, lang));
    if (r) {
      changed(r.testing);
      if (r.ai) {                                         // test mode on: every channel off (the owner, 2026-11-21)
        setAi(r.ai);
        onAi(r.ai);
      }
    }
  };
  const add = async (e: FormEvent) => {
    e.preventDefault();
    const typed = who.trim();
    if (!/^@?[A-Za-z0-9._]{1,32}$/.test(typed)) {
      toast(p.bad);
      return;
    }
    const r = await run("add", () => server.post<{ testing: Testing; added: boolean }>("/api/seller/testers", { scope, who: typed }, lang));
    if (r) {
      changed(r.testing);
      setWho("");
      toast(r.added ? fill(p.added, { who: typed }) : p.there);
    }
  };
  const remove = async (x: Tester) => {
    const r = await run(`rm${x.id}`, () => server.post<{ testing: Testing }>(`/api/seller/testers/${x.id}/remove`, {}, lang));
    if (r) changed(r.testing);
  };
  const toggle = (checked: boolean, label: string, key: string, onFlip: () => void, locked = false,
                  words: [string, string] = [s.top.on, s.top.off]) => (
    <button type="button" role="switch" className="sd-switch" aria-checked={checked} aria-label={label}
            disabled={!manage || locked || busy === key} title={locked ? p.locked : undefined} onClick={onFlip}>
      <span className="knob" aria-hidden="true" />{checked ? words[0] : words[1]}
    </button>
  );
  const wait = async (seconds: number) => {
    const r = await run("wait", () => server.post<{ testing: Testing }>("/api/seller/reply-delay", { seconds }, lang));
    if (r) {
      changed(r.testing);
      toast(fill(p.waitSaved, { n: seconds }));
    }
  };
  const waited = t.wait?.seconds ?? 3;
  return (
    <div className="sd-panel" id="sd-panel">
      <h3>{p.title}</h3>
      <p className="lead">{p.lead}</p>
      <div className={`sd-panel-rows${t.on ? " locked" : ""}`}>
        {shown.map((c) => (
          <div key={c} className="sd-panel-row" data-channel={c}>
            <span className="sd-panel-name"><Brand channel={c} />{chName(c, s)}</span>
            {toggle(!ai[c]?.off, chName(c, s), c, () => void flip(c), t.on)}
          </div>
        ))}
        {t.on && <p className="sd-muted sd-panel-locked" id="sd-panel-locked">{p.locked}</p>}
      </div>
      <div className="sd-panel-row sd-panel-wait">
        <span className="sd-panel-name"><b>{p.wait}</b><small>{p.waitHint}</small></span>
        <select id="sd-wait" value={String(waited)} disabled={!manage || busy === "wait"} aria-label={p.wait}
                onChange={(e) => void wait(Number(e.target.value))}>
          {[...new Set([5, 10, 15, 20, 30, 45, 60, waited])].sort((a, b) => a - b).map((n) => (
            <option key={n} value={String(n)}>{fill(p.seconds, { n })}</option>
          ))}
        </select>
      </div>
      <div className={`sd-panel-test${t.on ? " on" : ""}`}>
        <div className="sd-panel-row">
          <span className="sd-panel-name"><b>{p.test}</b><small>{t.on ? p.testOn : p.testOff}</small></span>
          {toggle(t.on, p.test, "test", () => void testing(!t.on), false, [p.testYes, p.testNo])}
        </div>
        {t.on && (
          <>
            <div className="seg sd-scope" role="tablist" aria-label={p.test}>
              {(["telegram", "instagram"] as const).map((x) => (
                <button key={x} type="button" role="tab" aria-selected={scope === x} className={scope === x ? "on" : ""}
                        onClick={() => setScope(x)}>
                  <Brand channel={x === "instagram" ? "ig" : "tg"} />{x === "instagram" ? "Instagram" : "Telegram"}
                </button>
              ))}
            </div>
            <form className="sd-tester-add" onSubmit={(e) => void add(e)}>
              <input value={who} onChange={(e) => setWho(e.target.value)} disabled={!manage} autoComplete="off"
                     placeholder={scope === "instagram" ? p.igWho : p.tgWho} aria-label={scope === "instagram" ? p.igWho : p.tgWho} />
              <button type="submit" className="btn small primary" disabled={!manage || !who.trim() || busy === "add"}>
                <Icon name="adduser" className="i sm" />{p.add}
              </button>
            </form>
            <ul className="sd-testers">
              {t.testers.map((x) => (
                <li key={x.id} data-scope={x.scope}>
                  <Brand channel={x.scope === "instagram" ? "ig" : "tg"} /><span>{x.who}</span>
                  <button type="button" className="btn small ghost" aria-label={fill(p.remove, { who: x.who })}
                          disabled={!manage || busy === `rm${x.id}`} onClick={() => void remove(x)}>
                    <Icon name="trash" className="i sm" />
                  </button>
                </li>
              ))}
              {!t.testers.length && <li className="sd-muted">{p.none}</li>}
            </ul>
            {t.env_testers > 0 && <p className="sd-muted">{fill(p.env, { n: t.env_testers })}</p>}
          </>
        )}
      </div>
      <div className="actions"><button type="button" className="btn" onClick={closeModal}>{p.close}</button></div>
    </div>
  );
}

/** The page's top right: one button to the channels and testing panel (the owner, 2026-11-21: «sozlamalar tugmasi
 *  qolsin, qolgan shart emas»): each channel's AI switch, test mode and the testers are inside it. */
function TopStatus({ ov, ai, setAi, s, onTesting }: {
  ov: Overview; ai: AiState; setAi: (a: AiState) => void; s: SellerTexts; onTesting: (t: Testing) => void;
}) {
  const { openModal } = useMonitor();
  const panel = () => openModal(<ChannelsPanel ov={ov} ai={ai} s={s} onAi={setAi} onTesting={onTesting} />);
  return (
    <div className="sd-top" id="sd-top">
      <button type="button" className="sd-chip" id="sd-panel-open" onClick={panel}>
        <Icon name="setup" className="i sm" />{s.panel.open}
      </button>
    </div>
  );
}

/* ------------------------------------------------------------------ Conversations */
type Filter = keyof SellerTexts["filters"];
const FILTERS: readonly Filter[] = ["all", "wait", "staff", "hot", "handoff", "buy"];

interface InboxProps {
  active: boolean; ov: Overview; ai: AiState; setAi: (a: AiState) => void; setClock: (c: Clock) => void; fmt: Fmt; s: SellerTexts;
}

function Inbox({ active, ov, ai, setAi, setClock, fmt, s }: InboxProps) {
  const { server, lang, toast, can } = useMonitor();
  const [list, setList] = useState<ConvItem[] | null>(null);
  const [typed, setTyped] = useState("");
  const q = typed.trim();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [acct, setAcctState] = useState<string>(() => stored(ACCOUNT_KEY) || "all");   // "all", "tg" or "ig:<brand>"
  const setAcct = (key: string) => { setAcctState(key); store(ACCOUNT_KEY, key); };
  const [filter, setFilter] = useState<Filter>("all");
  const [sel, setSel] = useState<number | null>(null);
  const [conv, setConv] = useState<Conversation | null>(null);
  const [pages, setPages] = useState(1);
  const [fresh, setFresh] = useState<Set<number>>(new Set());
  const [showCard, setShowCard] = useState(false);
  const [acts, setActs] = useState(() => stored(ACTS_KEY) !== "0");
  const seq = useRef(0);
  const known = useRef<Map<number, number> | null>(null);
  const selRef = useRef<number | null>(null);
  selRef.current = sel;
  const chips = useRef<HTMLDivElement>(null);

  /** The filters' row scrolls sideways: its edges fade where more chips are (seller.css, data-more). */
  const edges = useCallback(() => {
    const el = chips.current;
    if (!el) return;
    const more = [el.scrollLeft > 2 ? "l" : "", el.scrollLeft + el.clientWidth < el.scrollWidth - 2 ? "r" : ""].filter(Boolean).join(" ");
    if (more) el.dataset.more = more;
    else delete el.dataset.more;
  }, []);
  useEffect(() => {
    edges();
    window.addEventListener("resize", edges);
    return () => window.removeEventListener("resize", edges);
  }, [edges, list, acct, filter, active]);

  const staffAnswers = useCallback((c: ConvItem) => c.paused || ai[c.channel].off, [ai]);
  const waiting = useCallback((c: ConvItem) => Boolean(c.waiting_since) && (staffAnswers(c) || fmt.now() - (c.waiting_since || 0) > STUCK_MS),
    [staffAnswers, fmt]);
  const passes = useCallback((c: ConvItem, f: Filter) => {
    if (f === "wait") return waiting(c);
    if (f === "staff") return c.paused;
    if (f === "hot") return c.heat === "hot";
    if (f === "handoff") return c.handoffs > 0;
    if (f === "buy") return c.orders + c.leads > 0;
    return true;
  }, [waiting]);

  const loadList = useCallback(async () => {
    const mine = ++seq.current;
    const r = await server.get<ConvList>(`/api/seller/conversations${q.length >= 2 ? `?q=${encodeURIComponent(q)}` : ""}`, lang);
    if (mine !== seq.current) return;
    if (known.current && !q) {
      const news: string[] = [];
      const add = new Set<number>();
      for (const c of r.items) {
        if (c.last_dir === "in" && c.id !== selRef.current && (known.current.get(c.id) ?? 0) < c.last_at) {
          add.add(c.id);
          news.push(nameOf(s, c.name, c.channel));
        }
      }
      if (add.size) {
        setFresh((old) => new Set([...old, ...add]));
        toast(fill(s.newMessages, { names: news.slice(0, 2).join(", ") + (news.length > 2 ? ` +${news.length - 2}` : "") }));
      }
    }
    if (!q) known.current = new Map(r.items.map((c) => [c.id, c.last_at]));
    setList(r.items);
    setAccounts(r.accounts || []);
    setAi(r.ai);
    setClock({ tz: ov.tz, offset: r.now - Date.now() });
  }, [server, lang, q, s, toast, setAi, setClock, ov.tz]);

  const loadConv = useCallback(async (id: number, p: number) => {
    const d = await server.get<Conversation>(`/api/seller/conversations/${id}?pages=${p}`, lang);
    if (selRef.current === id) setConv(d);
  }, [server, lang]);

  useEffect(() => {
    if (!active) return;
    const tick = () => {
      if (document.hidden) return;
      loadList().catch(() => undefined);
      if (selRef.current !== null) loadConv(selRef.current, pages).catch(() => undefined);
    };
    const first = window.setTimeout(tick, q ? 250 : 0);
    const id = window.setInterval(tick, POLL_MS);
    return () => { window.clearTimeout(first); window.clearInterval(id); };
  }, [active, loadList, loadConv, pages, q]);

  const open = (id: number) => {
    setSel(id);
    setConv(null);
    setPages(1);
    setFresh((old) => { const n = new Set(old); n.delete(id); return n; });
    loadConv(id, 1).catch((err) => toast(errText(s, err)));
  };

  useEffect(() => {                       // a wide screen opens the newest conversation
    if (sel === null && list && list.length && window.matchMedia?.("(min-width: 1100px)").matches) open(list[0].id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list]);

  const picked = acct === "all" || accounts.some((a) => a.key === acct) ? acct : "all";   // an account taken away: all
  const inAccount = (c: ConvItem) => picked === "all" || acctOf(c) === picked;
  const shown = (list || []).filter((c) => inAccount(c) && passes(c, filter));
  const refresh = async () => {
    await loadList();
    if (sel !== null) await loadConv(sel, pages);
  };
  const act = async (path: string, body: unknown, ok?: string) => {
    try {
      await server.post(path, body, lang);
      if (ok) toast(ok);
      await refresh();
    } catch (err) {
      toast(errText(s, err));
    }
  };

  return (
    <div className={`sd-inbox${sel !== null ? " open-thread" : ""}${showCard ? " show-card" : ""}`} id="sd-inbox">
      <div className="sd-pane sd-list">
        <div className="sd-list-head">
          <label className="sd-search">
            <Icon name="search" />
            <input id="sd-q" type="search" placeholder={s.search} autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} />
          </label>
          <select className="sd-acct" id="sd-account" aria-label={s.account} value={picked}
                  onChange={(e) => setAcct(e.target.value)}>
            <option value="all">{s.allAccounts} ({(list || []).length})</option>
            {accounts.map((a) => (
              <option key={a.key} value={a.key}>
                {accountName(a, ov.health.telegram.bot, ov.health.telegram_account?.account, s)} ({(list || []).filter((c) => acctOf(c) === a.key).length})
              </option>
            ))}
          </select>
          <div className="sd-chips" id="sd-filters" ref={chips} onScroll={edges}>
            {FILTERS.map((f) => (
              <button key={f} type="button" data-f={f} className="sd-filter" aria-pressed={filter === f} onClick={() => setFilter(f)}>
                {s.filters[f]}<span className="c">{(list || []).filter((c) => inAccount(c) && passes(c, f)).length}</span>
              </button>
            ))}
          </div>
        </div>
        <div className="sd-conv-list" id="sd-list">
          {list === null ? <LoadingPanel /> : shown.length ? shown.map((c) => (
            <button key={c.id} type="button" className={`sd-conv${fresh.has(c.id) ? " fresh" : ""}`} data-id={c.id}
                    aria-current={c.id === sel} onClick={() => open(c.id)}>
              <Avatar name={nameOf(s, c.name, c.channel)} channel={c.channel} />
              <span className="sd-conv-name">{nameOf(s, c.name, c.channel)}</span>
              <span className="sd-conv-time">{fmt.sameDay(c.last_at, fmt.now()) ? fmt.t(c.last_at) : fmt.d(c.last_at)}</span>
              <span className="sd-conv-snip"><Snippet c={c} s={s} /></span>
              <span className="sd-conv-meta">
                {fresh.has(c.id) && <span className="sd-pill ok">{s.newMessage}</span>}
                <Pills c={c} s={s} fmt={fmt} waiting={waiting(c)} staff={staffAnswers(c)} />
                <span className="sd-conv-handle">{c.handle}{c.brand ? ` · ${c.brand}` : ""}</span>
              </span>
            </button>
          )) : <div className="sd-empty">{q ? s.noneFound : list.length ? s.noneInFilter : s.noneYet}</div>}
        </div>
      </div>
      <div className="sd-pane sd-thread" id="sd-thread">
        {sel === null ? <div className="sd-empty">{s.pickOne}</div> : !conv ? <LoadingPanel /> : (
          <Thread conv={conv} ai={ai} fmt={fmt} s={s} acts={acts} pause={ov.pause_minutes}
                  canAnswer={can("seller.answer")}
                  onBack={() => setSel(null)}
                  onActs={() => { setActs(!acts); store(ACTS_KEY, acts ? "0" : "1"); }}
                  onCard={() => setShowCard(!showCard)}
                  onOlder={() => { const p = pages + 1; setPages(p); loadConv(conv.customer.id, p).catch(() => undefined); }}
                  onTake={() => act(`/api/seller/conversations/${conv.customer.id}/take`, {}, s.takenToast)}
                  onRelease={() => act(`/api/seller/conversations/${conv.customer.id}/release`, {}, s.releasedToast)}
                  onSent={refresh} />
        )}
      </div>
      <aside className="sd-pane sd-card" id="sd-card" aria-label={s.card}>
        {conv && sel !== null && (
          <Card c={conv.customer} ai={ai} fmt={fmt} s={s} canAnswer={can("seller.answer")} onClose={() => setShowCard(false)}
                onStage={(body) => act(`/api/seller/conversations/${conv.customer.id}/stage`, body)}
                onStatus={(oid, st) => act(`/api/seller/orders/${oid}/status`, { status: st }, `#${oid}: ${s.statuses[st]}`)} />
        )}
      </aside>
    </div>
  );
}

/** An account as the picker names it: "Telegram · @bot", "Instagram · @account (Brand)". */
function accountName(a: Account, bot?: string, account?: string, s?: SellerTexts): string {
  if (a.channel === "tg") return `Telegram${bot ? ` · @${bot}` : ""}`;
  if (a.channel === "tga") return `${chName("tga", s)}${account ? ` · @${account}` : ""}`;
  if (a.channel === "amo") return "amoCRM";
  const who = a.username ? `@${a.username}` : a.brand;
  return `Instagram${who ? ` · ${who}` : ""}${a.username && a.brand ? ` (${a.brand})` : ""}`;
}

function Snippet({ c, s }: { c: ConvItem; s: SellerTexts }) {
  const who = c.last_dir === "in" ? null : c.last_author === "bot" ? <b className="sd-who-ai">{s.bot}: </b>
    : c.last_author === "staff_app" ? <b className="sd-who-s">{c.channel === "tga" ? s.staffAppTg : s.staffApp}: </b> : <b className="sd-who-s">{s.staff}: </b>;
  return (
    <>
      {who}
      {c.last_error && <b className="sd-who-bad">⚠ {s.notSent}: </b>}
      {c.last_kind === "comment" ? `${s.comment}: ` : ""}{c.last_text}
    </>
  );
}

function Pills({ c, s, fmt, waiting, staff }: { c: ConvItem; s: SellerTexts; fmt: Fmt; waiting: boolean; staff: boolean }) {
  const out: ReactNode[] = [];
  if (c.heat) out.push(<span key="h" className="sd-pill"><span className={`sd-heat h-${c.heat}`} />{s.heats[c.heat][0]}</span>);
  if (c.paused) out.push(<span key="p" className="sd-pill sel">{c.taken_by || s.withStaff}</span>);
  if (c.waiting_since && waiting) {
    out.push(<span key="w" className={`sd-pill ${staff ? "warn" : "bad"}`}>{fill(staff ? s.waitingFor : s.botSilent, { ago: ago(s, fmt.now() - c.waiting_since) })}</span>);
  } else if (c.waiting_since) out.push(<span key="w" className="sd-pill ai">{s.botWriting}</span>);
  if (c.orders) out.push(<span key="o" className="sd-pill ok">{s.order}{c.orders > 1 ? ` ×${c.orders}` : ""}</span>);
  if (c.leads) out.push(<span key="l" className="sd-pill acc">{s.leadPill}</span>);
  return <>{out}</>;
}

/* ------------------------------------------------------------------ one conversation */
interface ThreadProps {
  conv: Conversation; ai: AiState; fmt: Fmt; s: SellerTexts; acts: boolean; pause: number; canAnswer: boolean;
  onBack: () => void; onActs: () => void; onCard: () => void; onOlder: () => void; onTake: () => void; onRelease: () => void;
  onSent: () => Promise<void>;
}

function eventText(s: SellerTexts, e: Event): string {
  const st = e.status ? (s.statuses[e.status as OrderStatus] || e.status) : "";
  if (e.type === "search") {
    const found = e.found == null ? s.searchError : e.found ? fill(s.found, { n: e.found }) : s.notFound;
    return fill(s.actSearch, { q: e.summary, found });
  }
  if (e.type === "order") return fill(s.actOrder, { id: e.id || "", summary: e.summary, status: st });
  if (e.type === "lead") return fill(s.actLead, { id: e.id || "", name: e.name || "", phone: e.phone || "", summary: e.summary, status: st });
  if (e.type === "handoff") return fill(s.actHandoff, { id: e.id || "", summary: e.summary, status: st });
  return fill(s.actDemand, { q: e.summary, status: e.status === "out_of_stock" ? s.outOfStock : s.notSold });
}

function errTag(s: SellerTexts, m: Line): ReactNode {
  if (!m.error) return null;
  if (m.error === "held") return <span className="sd-pill warn">{s.heldStaff}</span>;
  if (m.error === "ai_off") return <span className="sd-pill warn">{s.heldAi}</span>;
  if (m.error === "test_mode") return <span className="sd-pill warn">{s.heldTest}</span>;
  const [code, ...rest] = m.error.split(": ");
  return <span className="sd-pill bad" title={codeText(s, code, { detail: rest.join(": ") })}>{s.notSent}</span>;
}

const PHOTO_KINDS = ["photo", "image", "sticker"];

/** The page's address of a line's n-th file. */
function mediaSrc(id: number, n: number): string {
  return `/api/seller/media/${id}/${n}`;
}

function Media({ m, s, onOpen }: { m: Line; s: SellerTexts; onOpen?: (src: string) => void }) {
  const { openModal } = useMonitor();
  const [failed, setFailed] = useState<Set<number>>(new Set());
  if (!m.media.length) return null;
  const fail = (i: number) => setFailed((old) => new Set([...old, i]));
  return (
    <div className="sd-media">
      {m.media.map((x, i) => {
        const src = mediaSrc(m.id, i);
        if (failed.has(i)) return x.kind === "sticker" ? null : <span key={i} className="sd-pill">{s.fileFailed}</span>;
        if (PHOTO_KINDS.includes(x.kind)) {
          return <img key={i} src={src} alt={s.photoAlt} loading="lazy" onError={() => fail(i)}
                      onClick={() => (onOpen ? onOpen(src) : openModal(<Lightbox srcs={[src]} start={0} s={s} />, { wide: true }))} />;
        }
        if (["voice", "audio"].includes(x.kind)) return <audio key={i} controls preload="none" src={src} onError={() => fail(i)} />;
        if (["video", "video_note", "ig_reel", "reel", "animation"].includes(x.kind)) return <video key={i} controls preload="none" src={src} onError={() => fail(i)} />;
        if (["document", "file"].includes(x.kind)) return <a key={i} className="btn small" href={src} target="_blank" rel="noopener noreferrer">{s.openFile}{x.name ? ` · ${x.name}` : ""}</a>;
        return null;
      })}
    </div>
  );
}

/** The desk's notes in a line ([rasm], [ovozli xabar: «…»], [rasm: «…»], [video] …): what the desk heard or saw. */
const NOTE = /\[(rasm|ovozli xabar|video|dumaloq video)(?::\s*«([\s\S]*?)»)?\]/g;
const SHOWN: Record<string, string[]> = { rasm: ["photo", "image", "sticker"], "ovozli xabar": ["voice", "audio"],
  video: ["video", "video_note", "ig_reel", "reel", "animation"], "dumaloq video": ["video_note", "video"] };

/** A line's words: a bare note is left out when its picture, voice or video is shown above it (Media); what the desk
    heard or saw (a voice message's words, a picture's description) is folded under "Details" (the owner, 2026-11-21) —
    on every channel, the customer's lines, the seller's and staff's. */
export function LineText({ m, s, rich }: { m: Line; s: SellerTexts; rich: boolean }) {
  const kinds = new Set(m.media.map((x) => x.kind));
  const notes: string[] = [];
  const rest = m.text.replace(NOTE, (all, kind: string, said?: string) => {
    if (said && said.trim()) {
      notes.push(said.trim());
      return "";
    }
    return (SHOWN[kind] || []).some((k) => kinds.has(k)) ? "" : all;
  }).replace(/[ \t]{2,}/g, " ").trim();
  return (
    <>
      {rest && <div className="sd-msg-text">{rich ? <Rich text={rest} /> : rest}</div>}
      {notes.map((said, i) => (
        <details key={i} className="sd-note">
          <summary>{s.details}</summary>
          <div>{said}</div>
        </details>
      ))}
    </>
  );
}

/** Pictures sent one after another (an album): what the desk saw in each, under one Details, numbered. */
function AlbumNotes({ lines, s }: { lines: readonly Line[]; s: SellerTexts }) {
  const said: string[] = [];
  for (const m of lines) {
    for (const hit of m.text.matchAll(NOTE)) if (hit[2]?.trim()) said.push(hit[2].trim());
  }
  if (!said.length) return null;
  return (
    <details className="sd-note">
      <summary>{s.details}</summary>
      {said.map((t, i) => <div key={i}>{said.length > 1 ? `${i + 1}. ` : ""}{t}</div>)}
    </details>
  );
}

/** A line that is only pictures (no words but the desk's notes), so it may join an album. */
function picturesOnly(m: Line): boolean {
  return m.media.length > 0 && m.media.every((x) => PHOTO_KINDS.includes(x.kind)) && !m.error
    && !m.text.replace(NOTE, "").trim();
}

const ALBUM_GAP = 30_000;            // pictures this close one after another, by the same person: shown as one album

function Thread({ conv, ai, fmt, s, acts, pause, canAnswer, onBack, onActs, onCard, onOlder, onTake, onRelease, onSent }: ThreadProps) {
  const { openModal } = useMonitor();
  const c = conv.customer;
  const box = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const lastId = useRef<string>("");
  const name = nameOf(s, c.name, c.channel);
  type Row = (Line & { _t: "m" }) | (Event & { _t: "e" });
  // the seller's actions when asked for (acts); a customer given to an operator in amoCRM always (the owner, 2026-11-17)
  const rows: Row[] = [...conv.messages.map((m) => ({ ...m, _t: "m" as const })),
    ...conv.events.filter((e) => acts || e.type === "amo").map((e) => ({ ...e, _t: "e" as const }))]
    .sort((a, b) => a.at - b.at || (a._t === "m" ? -1 : 1));

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const key = `${c.id}:${conv.messages.at(-1)?.id}`;
    if (atBottom.current || !lastId.current.startsWith(`${c.id}:`)) el.scrollTop = el.scrollHeight;
    lastId.current = key;
  }, [conv, c.id]);

  const keyOf = (m: Row) => (m._t === "m" ? (m.dir === "in" ? "c" : m.author + (m.staff || "")) : "");
  const near = (x: Row | undefined, y: Row | undefined) => Boolean(x && y && x._t === "m" && y._t === "m" && keyOf(x) === keyOf(y)
    && fmt.sameDay(x.at, y.at) && Math.abs(y.at - x.at) < 5 * 60_000);
  /** Two lines of one album: both only pictures, by the same person, close one after another. */
  const together = (x: Row | undefined, y: Row | undefined) => Boolean(x && y && x._t === "m" && y._t === "m"
    && picturesOnly(x) && picturesOnly(y) && keyOf(x) === keyOf(y) && Math.abs(y.at - x.at) < ALBUM_GAP);
  // every picture of the conversation, in order: the Lightbox goes through them with ← and →
  const photos = rows.flatMap((r) => (r._t === "m" ? r.media.flatMap((x, n) => (PHOTO_KINDS.includes(x.kind) ? [mediaSrc(r.id, n)] : [])) : []));
  const open = (src: string) => openModal(<Lightbox srcs={photos} start={Math.max(0, photos.indexOf(src))} s={s} />, { wide: true });
  const out: ReactNode[] = [];
  let lastDay = "";
  rows.forEach((m, i) => {
    const day = fmt.d(m.at);
    if (day !== lastDay) {
      out.push(<div key={`d${i}`} className="sd-day">{fmt.sameDay(m.at, fmt.now()) ? s.today : fmt.sameDay(m.at, fmt.now() - 864e5) ? s.yesterday : day}</div>);
      lastDay = day;
    }
    if (m._t === "e" && m.type === "amo") {
      out.push(
        <div key={`e${i}`} className="sd-sys sd-amo-added" data-handoff={m.id}>
          <span className="sd-pill sel">{m.operator ? fill(s.amoAdded, { who: m.operator }) : s.amoAddedNoName}</span>
          <span className="sd-mono">{fmt.when(m.at)}</span>
        </div>,
      );
      return;
    }
    if (m._t === "e") {
      out.push(<div key={`e${i}`} className={`sd-sys sd-act ev-${m.type}`}>{eventText(s, m)}<span className="sd-mono">{fmt.when(m.at)}</span></div>);
      return;
    }
    if (together(rows[i - 1], m)) return;                  // shown in the album that began before it
    const album: Line[] = [m];
    for (let j = i + 1; together(rows[j - 1], rows[j]); j++) album.push(rows[j] as Line);
    const last = rows[i + album.length - 1];
    const cont = near(rows[i - 1], m), more = near(last, rows[i + album.length]);
    const k = m.dir === "in" ? "c" : m.author === "bot" ? "ai" : "s";
    const grp = cont ? (more ? " g-mid" : " g-last") : more ? " g-first" : "";
    const who = cont ? "" : m.dir === "in" ? "" : m.author === "bot" ? s.bot
      : m.author === "staff_app" ? (c.channel === "tga" ? s.staffAppTg : s.staffApp) : (m.staff || s.staff);
    if (album.length > 1) {                                 // several pictures at once: together, as the customer sent them
      const pics = album.flatMap((x) => x.media.map((_, n) => mediaSrc(x.id, n)));
      out.push(
        <div key={`m${m.id}`} className={`sd-msg ${k}${grp} sd-album-msg`} data-id={m.id}>
          {who && <div className="sd-msg-who">{who}</div>}
          <div className={`sd-album n${Math.min(pics.length, 4)}`}>
            {pics.map((src) => <img key={src} src={src} alt={s.photoAlt} loading="lazy" onClick={() => open(src)} />)}
          </div>
          <AlbumNotes lines={album} s={s} />
          <div className="sd-msg-meta"><span className="sd-mono">{fmt.when(album[album.length - 1].at)}</span></div>
        </div>,
      );
      return;
    }
    const cls = `${m.kind === "command" ? " cmd" : ""}${m.error ? ` err${["held", "ai_off", "test_mode"].includes(m.error) ? " held" : ""}` : ""}`;
    out.push(
      <div key={`m${m.id}`} className={`sd-msg ${k}${grp}${cls}`} data-id={m.id}>
        {who && <div className="sd-msg-who">{who}</div>}
        {m.kind === "comment" && <div className="sd-msg-kind">{s.comment}</div>}
        {m.kind === "comment_reply" && <div className="sd-msg-kind">{s.commentReply}</div>}
        <Media m={m} s={s} onOpen={open} />
        <LineText m={m} s={s} rich={k !== "c"} />
        <div className="sd-msg-meta">{errTag(s, m)}<span className="sd-mono">{fmt.when(m.at)}</span></div>
      </div>,
    );
  });
  if (!rows.length) out.push(<div key="none" className="sd-sys">{s.noLines}</div>);
  const aiOff = ai[c.channel].off;
  return (
    <>
      <div className="sd-thread-head">
        <button type="button" className="btn small sd-only-narrow" onClick={onBack} aria-label="←"><Icon name="left" /></button>
        <Avatar name={name} channel={c.channel} />
        <div className="sd-th-id">
          <div className="sd-th-title" id="sd-th-title">{name}</div>
          <div className="sd-th-sub"><Brand channel={c.channel} />{chName(c.channel, s)}{c.brand ? ` · ${c.brand}` : ""}
            {c.handle && <><span className="sd-sep" />{c.handle}</>}<span className="sd-sep" />{sourceText(s, c.source)}</div>
        </div>
        <div className="sd-th-actions">
          {c.paused ? (
            <>
              <span className="sd-pill sel" title={c.paused_until ? fill(s.silentUntil, { when: fmt.dt(c.paused_until) }) : ""}>{fill(s.staffHas, { who: c.taken_by || (c.channel === "tga" ? s.byTgApp : c.channel === "ig" ? s.byIgApp : "—") })}</span>
              {canAnswer && <button type="button" className="btn small" id="sd-release" title={s.releaseTitle} onClick={onRelease}>{s.release}</button>}
            </>
          ) : canAnswer && <button type="button" className="btn primary small" id="sd-take" title={s.takeTitle} onClick={onTake}>{s.take}</button>}
          <button type="button" className="btn small sd-hide-narrow" aria-pressed={acts} onClick={onActs}>{acts ? s.actsShown : s.actsHidden}</button>
          <button type="button" className="btn small sd-only-mid" onClick={onCard}>{s.card}</button>
        </div>
      </div>
      <div className="sd-msgs" ref={box} id="sd-msgs" onScroll={(e) => {
        const el = e.currentTarget;
        atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
      }}>
        {conv.more && <div className="sd-more"><button type="button" className="btn small" onClick={onOlder}>{fill(s.older, { n: conv.total })}</button></div>}
        {out}
      </div>
      <Composer c={c} aiOff={aiOff} pause={pause} s={s} canAnswer={canAnswer} onSent={onSent} />
    </>
  );
}

/* ------------------------------------------------------------------ pictures staff send (the owner, 2026-11-21) */
const MAX_PICS = 10;
const PIC_BYTES = 8 * 2 ** 20;                    // Instagram takes a picture up to 8 MB (seller/pictures.py MAX_BYTES)
const PIC_SIDE = 2560;

type Pic = { key: number; blob: Blob; url: string };

/** A picture as Telegram and Instagram both take it: a JPEG or PNG within 8 MB as it is; anything else the browser
 *  reads (a WebP, a GIF's first frame, a big photo) drawn again as a JPEG, at most PIC_SIDE pixels a side. */
async function sendable(file: Blob): Promise<Blob> {
  if ((file.type === "image/jpeg" || file.type === "image/png") && file.size <= PIC_BYTES) return file;
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, PIC_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("picture");
  ctx.fillStyle = "#fff";                               // a transparent picture on white, as a JPEG has no transparency
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  const jpeg = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/jpeg", 0.88));
  if (!jpeg || jpeg.size > PIC_BYTES) throw new Error("picture");
  return jpeg;
}

/** A picture's preview as a data: address (the pages' CSP allows data: pictures, not blob:). */
function dataUrl(blob: Blob): Promise<string> {
  return new Promise((done, fail) => {
    const reader = new FileReader();
    reader.onload = () => done(String(reader.result || ""));
    reader.onerror = () => fail(reader.error);
    reader.readAsDataURL(blob);
  });
}

function Composer({ c, aiOff, pause, s, canAnswer, onSent }: { c: Customer; aiOff: boolean; pause: number; s: SellerTexts; canAnswer: boolean; onSent: () => Promise<void> }) {
  const { server, lang, toast } = useMonitor();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [pics, setPics] = useState<Pic[]>([]);
  const area = useRef<HTMLTextAreaElement>(null);
  const chooser = useRef<HTMLInputElement>(null);
  const nextKey = useRef(1);
  useEffect(() => { setText(""); setPics([]); }, [c.id]);
  /** Pictures pasted, dropped or chosen: shown above the box until sent or removed. */
  const addPictures = async (files: readonly File[]) => {
    const images = files.filter((f) => f.type.startsWith("image/"));
    if (!images.length) return;
    let room = MAX_PICS - pics.length;
    if (images.length > room) toast(fill(s.picsMax, { n: MAX_PICS }));
    const added: Pic[] = [];
    for (const file of images) {
      if (room <= 0) break;
      try {
        const blob = await sendable(file);
        added.push({ key: nextKey.current++, blob, url: await dataUrl(blob) });
        room -= 1;
      } catch {
        toast(s.picBad);
      }
    }
    if (added.length) setPics((old) => [...old, ...added].slice(0, MAX_PICS));
    area.current?.focus();
  };
  const grow = (el: HTMLTextAreaElement) => {
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 150)}px`;
  };
  /** An emoji where the cursor is (or instead of what is selected), the cursor right after it. */
  const insert = (emoji: string) => {
    const el = area.current;
    const start = el?.selectionStart ?? text.length;
    const end = el?.selectionEnd ?? text.length;
    const next = (text.slice(0, start) + emoji + text.slice(end)).slice(0, 4000);
    setText(next);
    const at = Math.min(start + emoji.length, next.length);
    window.setTimeout(() => {                             // once React has put the new text in
      if (!el) return;
      el.setSelectionRange(at, at);
      grow(el);
    }, 0);
  };
  /** The pictures first, one by one (each its own message), then the words; a refusal stops there, what is left stays. */
  const send = async () => {
    const t = text.trim();
    if ((!t && !pics.length) || busy) return;
    setBusy(true);
    try {
      for (const pic of pics) {
        const r = await server.upload<SendDone>(`/api/seller/conversations/${c.id}/picture`, pic.blob);
        if (!r.ok) {
          toast(codeText(s, r.code, { detail: r.detail || "" }) || s.failed);
          await onSent();
          return;
        }
        setPics((old) => old.filter((p) => p.key !== pic.key));
      }
      if (t) {
        const r = await server.post<SendDone>(`/api/seller/conversations/${c.id}/send`, { text: t }, lang);
        if (!r.ok) toast(codeText(s, r.code, { detail: r.detail || "" }) || s.failed);
        else {
          setText("");
          if (area.current) area.current.style.height = "auto";
        }
      }
      await onSent();
    } catch (err) {
      toast(errText(s, err));
    } finally {
      setBusy(false);
    }
  };
  if (!canAnswer) return <div className="sd-composer"><div className="sd-hint">{s.viewOnly}</div></div>;
  if (c.channel === "amo") return <div className="sd-composer"><div className="sd-hint" id="sd-amo-hint">{s.amoInCrm}</div></div>;
  return (
    <div className="sd-composer"
         onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) e.preventDefault(); }}
         onDrop={(e) => {
           if (!e.dataTransfer.files.length) return;
           e.preventDefault();
           void addPictures([...e.dataTransfer.files]);
         }}>
      {!c.window_open && <div className="sd-banner warn">{s.windowClosed}</div>}
      {pics.length > 0 && (
        <div className="sd-pics" id="sd-pics">
          {pics.map((p) => (
            <figure key={p.key} className="sd-pic">
              <img src={p.url} alt={s.picAlt} />
              <button type="button" className="sd-pic-x" aria-label={s.picRemove} title={s.picRemove} disabled={busy}
                      onClick={() => setPics((old) => old.filter((x) => x.key !== p.key))}><Icon name="close" /></button>
            </figure>
          ))}
        </div>
      )}
      <div className="sd-composer-row">
        <EmojiPicker s={s} disabled={busy} onPick={insert} />
        <button type="button" className="sd-emoji-btn sd-attach" id="sd-attach" aria-label={s.attach} title={s.attach}
                disabled={busy || pics.length >= MAX_PICS} onClick={() => chooser.current?.click()}><Icon name="image" /></button>
        <input ref={chooser} type="file" id="sd-attach-file" accept="image/*" multiple hidden
               onChange={(e) => { const files = [...(e.target.files || [])]; e.target.value = ""; void addPictures(files); }} />
        <textarea ref={area} id="sd-compose" rows={1} placeholder={s.compose} value={text} maxLength={4000}
                  onChange={(e) => { setText(e.target.value); grow(e.target); }}
                  onPaste={(e) => {
                    const files = [...e.clipboardData.files].filter((f) => f.type.startsWith("image/"));
                    if (!files.length) return;
                    e.preventDefault();                       // a copied picture: shown above, not its file name typed
                    void addPictures(files);
                  }}
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }} />
        <button type="button" className="btn primary" id="sd-send" disabled={busy || (!text.trim() && !pics.length)} onClick={() => void send()}>{s.send}</button>
      </div>
      <div className="sd-hint">
        {aiOff && !c.paused ? fill(s.hintAiOff, { channel: chName(c.channel, s) }) : c.paused ? s.hintPaused : fill(s.hint, { n: Math.round(pause) })}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ the customer's card */
const STAGE_LINE: readonly Stage[] = ["new", "need", "offer", "decision", "ordered"];
const HEAT_LINE: readonly Heat[] = ["cold", "warm", "hot"];

function itemsText(items: Item[]): ReactNode {
  if (!items?.length) return null;
  return <ul className="sd-items">{items.map((i, n) => <li key={n}>{i.name} — {Number(i.quantity) || ""} {i.unit || ""}{i.price ? ` × ${Math.round(i.price).toLocaleString("ru-RU")} so‘m` : ""}</li>)}</ul>;
}

function tel(phone: string): string {
  return `tel:${phone.replace(/[^\d+]/g, "")}`;
}

function StatusSelect({ id, value, s, disabled, onChange }: { id: number; value: OrderStatus; s: SellerTexts; disabled?: boolean; onChange: (st: OrderStatus) => void }) {
  return (
    <select className="st-select sd-status" data-order={id} value={value} disabled={disabled} aria-label={s.statusLabel}
            onChange={(e) => onChange(e.target.value as OrderStatus)}>
      {(Object.keys(s.statuses) as OrderStatus[]).map((k) => <option key={k} value={k}>{s.statuses[k]}</option>)}
    </select>
  );
}

const ST_CLS: Record<OrderStatus, string> = { new: "warn", in_progress: "acc", done: "ok", cancelled: "" };

interface CardProps {
  c: Customer; ai: AiState; fmt: Fmt; s: SellerTexts; canAnswer: boolean; onClose: () => void;
  onStage: (body: { stage?: string; heat?: string }) => void; onStatus: (oid: number, st: OrderStatus) => void;
}

function Card({ c, ai, fmt, s, canAnswer, onClose, onStage, onStatus }: CardProps) {
  const name = nameOf(s, c.name, c.channel);
  const link = c.username ? (c.channel === "tg" || c.channel === "tga" ? `https://t.me/${encodeURIComponent(c.username)}` : `https://instagram.com/${encodeURIComponent(c.username)}`) : "";
  const left = c.channel === "ig" && c.last_in ? Math.max(0, 24 * 3600e3 - (fmt.now() - c.last_in)) : 0;
  const auto: Stage = c.stage || (c.orders.some((o) => o.kind === "order") ? "ordered" : "new");
  const lost = auto === "lost";
  const idx = STAGE_LINE.indexOf(auto);
  return (
    <>
      <div className="sd-card-sec">
        <div className="sd-ct-row">
          <Avatar name={name} channel={c.channel} big />
          <div><div className="sd-ct-name">{name}</div><div className="sd-ct-sub">{c.handle || chName(c.channel, s)}</div></div>
          <button type="button" className="btn small sd-only-mid" onClick={onClose} aria-label="×"><Icon name="close" /></button>
        </div>
        <dl className="sd-kv">
          <dt>{s.channel}</dt><dd><Brand channel={c.channel} /> {chName(c.channel, s)}{c.brand ? ` · ${c.brand}` : ""}</dd>
          <dt>{s.firstContact}</dt><dd>{fmt.dt(c.created_at) || "—"}</dd>
          <dt>{s.cameFrom}</dt><dd>{sourceText(s, c.source)}</dd>
          <dt>{s.phone}</dt><dd>{c.phone ? <a href={tel(c.phone)}>{c.phone}</a> : <span className="sd-muted">{s.noPhone}</span>}</dd>
          <dt>{s.whoAnswers}</dt>
          <dd>{c.paused ? <>{fill(s.whoStaff, { who: c.taken_by || "—" })}{c.paused_until && <><br /><span className="sd-muted">{fill(s.silentUntil, { when: fmt.dt(c.paused_until) })}</span></>}</>
            : ai[c.channel].off ? s.whoAiOff : s.whoBot}</dd>
          {c.channel === "ig" && <><dt>{s.window}</dt><dd>{c.window_open ? fill(s.windowOpenLeft, { left: ago(s, left) }) : <span className="sd-pill warn">{s.windowShut}</span>}</dd></>}
          {c.missed > 0 && <><dt>{s.missed}</dt><dd>{fill(s.missedN, { n: c.missed })}</dd></>}
        </dl>
        {link && <a className="btn small" href={link} target="_blank" rel="noopener noreferrer"><Icon name="external" />{c.channel === "tg" || c.channel === "tga" ? s.openTg : s.openIg}</a>}
      </div>
      <div className="sd-card-sec">
        <div className="sd-sec-title">{s.heat} {!c.heat && <span className="sd-muted">{s.heatNone}</span>}</div>
        <div className="sd-wb">
          <div className="sd-wb-bar">{c.heat && <span className={`sd-wb-mark h-${c.heat}`} />}</div>
          <div className="sd-wb-opts" role="radiogroup" aria-label={s.heat}>
            {HEAT_LINE.map((h) => (
              <button key={h} type="button" role="radio" data-heat={h} aria-checked={c.heat === h} disabled={!canAnswer}
                      onClick={() => onStage({ heat: c.heat === h ? "" : h })}>{s.heats[h][0]}<small>{s.heats[h][1]}</small></button>
            ))}
          </div>
        </div>
      </div>
      <div className="sd-card-sec">
        <div className="sd-sec-title">{s.stageTitle} <span className="sd-muted">{c.stage && c.stage_by ? `${c.stage_by} · ${fmt.dt(c.stage_at)}` : s.stageAuto}</span></div>
        <ol className="sd-stages">
          {STAGE_LINE.map((k, i) => (
            <li key={k} className={!lost && i < idx ? "done" : !lost && i === idx ? "cur" : ""}>
              <button type="button" data-stage={k} aria-pressed={!lost && i === idx} disabled={!canAnswer}
                      onClick={() => onStage({ stage: k === auto && c.stage ? "" : k })}><span className="b" />{s.stages[k]}</button>
            </li>
          ))}
          <li className={`lost${lost ? " cur" : ""}`}>
            <button type="button" data-stage="lost" aria-pressed={lost} disabled={!canAnswer} onClick={() => onStage({ stage: lost ? "" : "lost" })}><span className="b" />{s.stages.lost}</button>
          </li>
        </ol>
      </div>
      <div className="sd-card-sec">
        <div className="sd-sec-title">{s.ordersTitle} <span className="sd-muted">{c.orders.length || ""}</span></div>
        {c.orders.length ? c.orders.map((o) => (
          <div key={o.id} className="sd-ord">
            <div className="sd-ord-head"><b>{s.kind1[o.kind]} #{o.id}</b><span className={`sd-pill ${ST_CLS[o.status]}`}>{s.statuses[o.status]}</span><span className="sd-muted sd-mono">{fmt.dt(o.at)}</span></div>
            <div>{o.summary}</div>{itemsText(o.items)}
            {(o.name || o.phone) && <div>{o.name} {o.phone && <a href={tel(o.phone)}>{o.phone}</a>}</div>}
            {o.address && <div className="sd-muted">{o.delivery === "delivery" ? s.delivery : s.pickup}: {o.address}</div>}
            <StatusSelect id={o.id} value={o.status} s={s} disabled={!canAnswer} onChange={(st) => onStatus(o.id, st)} />
          </div>
        )) : <div className="sd-muted sd-why">{s.ordersNone}</div>}
      </div>
      {c.demand.length > 0 && (
        <div className="sd-card-sec">
          <div className="sd-sec-title">{s.askedTitle}</div>
          <dl className="sd-kv">{c.demand.map((d, i) => <Fragment key={i}><dt>{d.query}</dt><dd>{d.status === "out_of_stock" ? s.outOfStock : s.notSold} · <span className="sd-mono sd-muted">{fmt.d(d.at)}</span></dd></Fragment>)}</dl>
        </div>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ Orders, leads, handoffs */
/** A phone as people read it: +998 90 123 45 67. */
function phoneText(phone: string): string {
  const m = /^\+998(\d{2})(\d{3})(\d{2})(\d{2})$/.exec(phone);
  return m ? `+998 ${m[1]} ${m[2]} ${m[3]} ${m[4]}` : phone;
}

function Orders({ active, fmt, s, hasOrders, openChat }: { active: boolean; fmt: Fmt; s: SellerTexts; hasOrders: boolean; openChat: () => void }) {
  const { server, lang, toast, can } = useMonitor();
  const kinds: OrderKind[] = hasOrders ? ["order", "lead"] : ["lead"];     // no handoffs' list (the owner, 2026-11-17)
  const [kind, setKind] = useState<OrderKind>(kinds[0]);
  useEffect(() => { if (!kinds.includes(kind)) setKind(kinds[0]); }, [hasOrders]); // eslint-disable-line react-hooks/exhaustive-deps
  const state = "all";                          // every status: no status tabs (the owner, 2026-11-17)
  const [brand, setBrandState] = useState<string>(() => stored(ORDERS_BRAND_KEY) || "");   // "" every brand (2026-11-14)
  const setBrand = (b: string) => { setBrandState(b); store(ORDERS_BRAND_KEY, b); };
  const [picked, setPicked] = useState<Sheet>(() => (stored(SHEET_KEY) === "chats" ? "chats" : "ads"));
  const pick = (k: Sheet) => { setPicked(k); store(SHEET_KEY, k); };
  const [page, setPage] = useState<OrdersPage | null>(null);
  const load = useCallback(() => {
    const only = brand ? `&brand=${encodeURIComponent(brand)}` : "";
    server.get<OrdersPage>(`/api/seller/orders?kind=${kind}&status=${state}${only}`, lang).then(setPage, (err) => toast(errText(s, err)));
  }, [server, lang, kind, brand, toast, s]);
  const brands = page?.brands || [];
  const allN = brands.reduce((a, b) => a + b.n, 0);
  // every lead is listed, from a chat or an ad (the owner, 2026-11-21: no ads run, leads come from the chats): leads of
  // one kind are one list with their own columns; leads from ads and from chats both are two sheets, Reklama (a lead
  // form's columns) first and Suhbat (a chat's), the one picked kept for the next visit
  const items = page?.items || [];
  const fromAds = kind === "lead" ? items.filter(fromAd).length : 0;
  const counts: Record<Sheet, number> = { ads: fromAds, chats: items.length - fromAds };
  const both = kind === "lead" && counts.ads > 0 && counts.chats > 0;
  const sheet: Sheet = both ? picked : kind === "lead" && counts.ads > 0 ? "ads" : "chats";
  const rows = both ? items.filter((o) => fromAd(o) === (sheet === "ads")) : items;
  const sheetName = (k: Sheet) => (k === "ads" ? s.sheetAds : s.sheetChats);
  useEffect(() => { if (active) load(); }, [active, load]);
  const change = async (oid: number, st: OrderStatus) => {
    try {
      await server.post(`/api/seller/orders/${oid}/status`, { status: st }, lang);
      toast(`#${oid}: ${s.statuses[st]}`);
      load();
    } catch (err) {
      toast(errText(s, err));
    }
  };
  const statusCell = (o: OrderRow) => (
    <StatusSelect id={o.id} value={o.status} s={s} disabled={!can("seller.answer")} onChange={(st) => void change(o.id, st)} />
  );
  return (
    <div className="sd-page-body" id="sd-orders">
      {kind === "lead" && <LeadNotifyBar s={s} />}
      {kinds.length > 1 && (
        <div className="sd-subtabs" role="tablist">
          {kinds.map((k) => (
            <button key={k} type="button" role="tab" data-kind={k} aria-selected={kind === k} className={kind === k ? "on" : undefined} onClick={() => setKind(k)}>
              {s.kinds[k]}{page?.counts[k] ? ` (${page.counts[k]})` : ""}
            </button>
          ))}
        </div>
      )}
      <div className="toolbar">
        {(brands.length > 0 || brand) && (
          <select className="sd-acct" id="sd-orders-brand" aria-label={s.brand} value={brand} onChange={(e) => setBrand(e.target.value)}>
            <option value="">{s.allBrands} ({allN})</option>
            {brand && !brands.some((b) => b.brand === brand) && <option value={brand}>{brand === "-" ? s.noBrand : brand} (0)</option>}
            {brands.map((b) => <option key={b.brand} value={b.brand}>{b.brand === "-" ? s.noBrand : b.brand} ({b.n})</option>)}
          </select>
        )}
        {kind !== "lead" && <span className="note">{s.ordersHelp[kind]}</span>}
      </div>
      {!page ? <LoadingPanel /> : (
        <>
          {both && (
            <div className="sd-sheets" role="tablist" aria-label={s.sheets}>
              {SHEETS.map((k) => (
                <button key={k} type="button" role="tab" data-sheet={k} aria-selected={sheet === k} className={sheet === k ? "on" : undefined}
                        onClick={() => pick(k)}>
                  {sheetName(k)}<span className="sd-seg-n">{counts[k]}</span>
                </button>
              ))}
            </div>
          )}
          <ListTable id="sd-orders-table" file={kind !== "lead" ? s.kinds[kind] : both ? `${s.leadsFile} — ${sheetName(sheet)}` : s.leadsFile}
                     rows={rows} columns={orderColumns({ s, fmt, kind, sheet, rows, openChat, statusCell })} rowKey={(o) => String(o.id)}
                     rowClass={(o) => (o.status === "done" || o.status === "cancelled" ? "sd-done" : undefined)} empty={s.nothingHere} copyCells />
        </>
      )}
    </div>
  );
}

/** What a lead, an order or a handoff is listed with, as columns of a sheet (the owner, 2026-11-15: «excel ko'rinishida»):
 *  a lead form's own questions each a column of their own; a chat's lead its channel, what it wants and where from. */
function orderColumns({ s, fmt, kind, sheet, rows, openChat, statusCell }: {
  s: SellerTexts; fmt: Fmt; kind: OrderKind; sheet: Sheet; rows: readonly OrderRow[]; openChat: () => void;
  statusCell: (o: OrderRow) => ReactNode;
}): Column<OrderRow>[] {
  const c = s.cols;
  const who = (o: OrderRow) => o.name || nameOf(s, o.customer, o.channel);
  const head: Column<OrderRow>[] = [
    { key: "id", label: c.no, value: (o) => o.id, right: true },
    { key: "at", label: c.date, value: (o) => fmt.iso(o.at) },
    { key: "customer", label: c.customer, main: true, value: who,
      cell: (o) => (
        <span className="sd-cell-who"><b>{who(o)}</b>
          {o.channel !== "form" && (
            <button type="button" className="sd-cell-chat" title={s.conversation} aria-label={s.conversation} onClick={openChat}><Icon name="chat" /></button>
          )}
        </span>
      ) },
    { key: "phone", label: c.phone, value: (o) => (o.phone ? phoneText(o.phone) : "") },
    { key: "brand", label: c.brand, value: (o) => o.brand || "" },
  ];
  const tail: Column<OrderRow>[] = [
    { key: "status", label: c.status, value: (o) => s.statuses[o.status], cell: statusCell },
    { key: "handled", label: c.handled, value: (o) => (o.handled_by ? `${o.handled_by} · ${fmt.dt(o.handled_at)}` : "") },
  ];
  if (kind === "lead" && sheet === "ads") {                 // a lead form: its campaign, its ad, then each question
    const questions: string[] = [];
    for (const o of rows) {
      for (const [q] of answersOf(o.summary)) if (q && !questions.includes(q) && questions.length < 12) questions.push(q);
    }
    const asked: Column<OrderRow>[] = questions.map((q, i) => ({
      key: `q${i}`, label: q, value: (o: OrderRow) => answersOf(o.summary).find(([k]) => k === q)?.[1] || "" }));
    return [...head,
      { key: "form", label: c.form, value: (o) => adParts(o)[0] },
      { key: "campaign", label: c.campaign, value: (o) => (adParts(o)[1] === "organic" ? s.srcFormOrganic : adParts(o)[1]) },
      { key: "ad", label: c.ad, value: (o) => adParts(o)[2],
        cell: (o) => (o.link?.startsWith("https://")                     // a press opens the ad (the owner, 2026-11-15)
          ? <a className="sd-cell-link" href={o.link} target="_blank" rel="noopener noreferrer"
               title={adParts(o)[3] ? `${adParts(o)[3]} — ${s.openAd}` : s.openAd}>
              {adParts(o)[2] || s.openAd}<Icon name="external" /></a>
          : <span title={adParts(o)[3] || undefined}>{adParts(o)[2]}</span>) },
      ...asked,
      { key: "more", label: c.wants, value: (o) => answersOf(o.summary).filter(([k]) => !k).map(([, a]) => a).join("; ") },
      ...tail];
  }
  const link = (href: string | undefined, label: string) => (href?.startsWith("https://")
    ? <a className="sd-cell-link" href={href} target="_blank" rel="noopener noreferrer">{label}<Icon name="external" /></a> : null);
  const lead: Column<OrderRow>[] = kind !== "lead" ? [] : [   // a chat's lead (the owner, 2026-11-20): who, what, how much, where
    { key: "username", label: c.username, value: (o) => (o.username ? `@${o.username}` : ""),
      cell: (o) => (o.username ? (link(o.chat_url, `@${o.username}`) || <span>@{o.username}</span>) : null) },
    { key: "asked", label: c.asked, value: (o) => o.asked || "" },
    { key: "amount", label: c.amount, right: true, value: (o) => (o.amount != null ? o.amount : ""),
      cell: (o) => (o.amount != null ? <span>{String(o.amount).replace(/\B(?=(\d{3})+(?!\d))/g, " ")}</span> : null) },
    { key: "links", label: c.links, value: (o) => [o.chat_url, o.sheet_url].filter(Boolean).join(" "),
      cell: (o) => <span className="sd-cell-links">{link(o.chat_url, s.openChatApp)}{link(o.sheet_url, s.openSheet)}</span> },
  ];
  return [...head,
    { key: "channel", label: c.channel, value: (o) => chName(o.channel, s),
      cell: (o) => <span className="sd-cell-ch"><Brand channel={o.channel} />{chName(o.channel, s)}</span> },
    kind === "order"
      ? { key: "order", label: c.order, value: (o) => [o.summary, ...(o.items || []).map((i) => `${i.name} ${Number(i.quantity) || ""} ${i.unit || ""}`.trim())]
          .filter(Boolean).join("; ") }
      : { key: "wants", label: kind === "handoff" ? c.matter : c.wants, value: (o) => o.summary },
    ...lead,
    { key: "region", label: kind === "order" ? c.delivery : c.region,
      value: (o) => (!o.address ? "" : kind === "order" ? `${o.delivery === "delivery" ? s.delivery : s.pickup}: ${o.address}` : o.address) },
    { key: "source", label: c.source, value: (o) => (o.source && o.source !== "organic" ? sourceText(s, o.source) : "") },
    ...tail];
}

/** A lead form's answers by their question («Qayerdansiz: Toshkent»); a line without one keeps "" as its question. */
function answersOf(text: string): [string, string][] {
  return String(text || "").split("\n").map((line): [string, string] => {
    const at = line.indexOf(": ");
    return at > 0 ? [line.slice(0, at).trim(), line.slice(at + 2).trim()] : ["", line.trim()];
  }).filter(([, a]) => a);
}

/** Who is told of each new lead (the owner, 2026-11-21): the company's main bot writes to one Telegram account chosen
 *  here — a @username or an id, greeted by the bot when it is chosen — else to the owner. */
function LeadNotifyBar({ s }: { s: SellerTexts }) {
  const { server, lang, toast, can, openModal, closeModal } = useMonitor();
  const [n, setN] = useState<LeadNotify | null>(null);
  useEffect(() => {
    server.get<LeadNotify>("/api/seller/lead-notify", lang).then(setN, () => setN(null));
  }, [server, lang]);
  if (!n) return null;
  const manage = can("seller.manage");
  const bot = n.bot ? `@${n.bot}` : s.notifyMainBot;
  const change = () => openModal(
    <>
      <h3>{s.notifyTitle}</h3>
      <p className="lead">{fill(s.notifyHow, { bot })}</p>
      <DialogForm go={s.notifySave} onSubmit={async (form) => {
        const who = (form.elements.namedItem("who") as HTMLInputElement).value.trim();
        let r: { ok: boolean; notify: LeadNotify; reached?: boolean };
        try {
          r = await server.post<{ ok: boolean; notify: LeadNotify; reached?: boolean }>("/api/seller/lead-notify/set", { who }, lang);
        } catch (err) {
          throw new Error(errText(s, err));
        }
        setN(r.notify);
        closeModal();
        toast(!r.notify.set ? s.notifyOwnerAgain : r.reached === false
          ? fill(s.notifyUnreached, { who: r.notify.label, bot })        // kept: the leads go there once it presses Start
          : fill(s.notifySaved, { who: r.notify.label }));
      }}>
        <InputRow id="sd-notify-who" name="who" label={s.notifyWho} placeholder="@username · 123456789"
                  defaultValue={n.set ? n.label : ""} autoComplete="off" maxLength={40} />
      </DialogForm>
    </>,
  );
  const test = async () => {
    try {
      await server.post("/api/seller/lead-notify/test", {}, lang);
      toast(fill(s.notifySent, { who: n.label }));
    } catch (err) {
      toast(errText(s, err));
    }
  };
  return (
    <div className="sd-notify" id="sd-lead-notify">
      <Icon name="telegram" />
      <span>{s.notifyLabel}</span>
      <b id="sd-notify-who-shown">{n.set ? n.label : s.notifyOwner}</b>
      <span className="sd-muted">{fill(s.notifyVia, { bot })}</span>
      {manage && <button type="button" className="btn small" id="sd-notify-change" onClick={change}>{s.notifyChange}</button>}
      {manage && n.set && <button type="button" className="btn small" id="sd-notify-test" onClick={() => void test()}>{s.notifyTest}</button>}
    </div>
  );
}

/** A lead that came from an ad (the ads' columns): a lead form's, or a chat opened from an ad — Direct (the owner,
 *  2026-11-16: «o'sha kelganlarni ham lidlar qatorida ko'rsatilsin»: such a person is a lead from their first line). */
function fromAd(o: OrderRow): boolean {
  return o.channel === "form" || String(o.source || "").startsWith("ad:");
}

/** The Ads sheet's form, campaign and ad of a lead: a lead form's (formParts), or for a chat opened from an ad its
 *  channel and the ad (its title, else its number). */
function adParts(o: OrderRow): [string, string, string, string] {
  if (String(o.source || "").startsWith("ad:")) {   // ad:<id>[ · <ad's name or title>[ · <campaign>]] (seller/forms.py)
    const [id = "", name = "", campaign = ""] = o.source.slice(3).split(" · ");
    return [chName(o.channel), campaign, id ? `#${id}` : "", name === "-" ? "" : name];
  }
  const [form, campaign, ad, id] = formParts(o.source);
  return [form, campaign, id ? `#${id}` : ad, id ? ad : ""];   // the owner, 2026-11-16: the ad by its id, not «1»
}

/** form:<form> · <campaign or organic> · <ad> · #<ad's id> (seller/forms.py) as its parts: form, campaign, ad's name,
 *  ad's id ("" for an entry kept before the id was). */
function formParts(src: string): [string, string, string, string] {
  if (!String(src || "").startsWith("form:")) return ["", "", "", ""];
  const all = src.slice(5).split(" · ");
  const id = all.find((p) => /^#\d{1,30}$/.test(p)) || "";
  const [form = "", campaign = "", ad = ""] = all.filter((p) => p !== id);
  return [form, campaign, ad, id.slice(1)];
}

