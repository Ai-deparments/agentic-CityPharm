/* The Marketing pages (marketing.view; agentco/apps/pages/services/marketing.py, docs/marketing.md → Marketing pages),
   in the menu under the Marketing department as the Sales pages are under Sales, one brand at a time: the analytics
   (#marketing-analytics: the last 30 days' numbers, followers and reach by day, the latest posts' likes, the reels'
   watch time, every post's numbers, the ads and the leads they brought, months, competitors and topics, the audience —
   laid out as the Instagram analytics page) and the Direct messages
   (#marketing-messages: the seller desk, seller/SellerDesk.tsx). Every page here reads what the runtime kept from
   Instagram and the ad account; none calls Meta. Colours by meaning, from the chart series: followers --series-1, reach
   --series-3, interest (likes, watch) and the people who came --series-2, ad spend --series-4. */
import { useEffect, useState, type ReactNode } from "react";
import { fill, type Lang } from "../../../lib/i18n";
import { Ago, LoadingPanel, vars } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import { count, dm, short, useSales } from "./logic";
import { Tile } from "./parts";
import { marketingTexts, type MarketingTexts } from "./texts";
import type { AdSums, AdsBlock, AnalyticsPage, Audience, BarItem, CampaignRow, Competition, MkSync, MonthRow,
  Point } from "./types";

const BRAND_KEY = "agentco-marketing-brand";

function savedBrand(): string | null {
  try {
    return localStorage.getItem(BRAND_KEY);
  } catch {
    return null;
  }
}

/** The brand shown, remembered by this browser; the server falls back to its first brand when it does not know it. */
function useBrand(): [string | null, (b: string) => void] {
  const [brand, setBrand] = useState<string | null>(savedBrand);
  return [brand, (b) => {
    try {
      localStorage.setItem(BRAND_KEY, b);
    } catch {
      /* remembered for this visit only */
    }
    setBrand(b);
  }];
}

function num(n: number | null | undefined): string {
  return n === null || n === undefined ? "—" : count(n);
}

/** Money in the ad account's currency: so'm in short ("1,25 mln so'm"), any other with its cents ("12.50 USD"). */
function money(n: number | null | undefined, cur: string, lang: Lang): string {
  if (n === null || n === undefined) return "—";
  if (cur === "UZS") return `${short(n, lang)} so'm`;
  const cents = Math.round(n * 100);
  const text = `${count(Math.trunc(cents / 100))}${lang === "uz" ? "," : "."}${String(Math.abs(cents % 100)).padStart(2, "0")}`;
  return cur ? `${text} ${cur}` : text;
}

function pct(n: number | null | undefined): string {
  return n === null || n === undefined ? "—" : `${n}%`;
}

/** "+12%" against the 30 days before, or null when there is nothing to set it against. */
function change(now: number, before: number | null | undefined): string | null {
  if (before === null || before === undefined || !before) return null;
  const v = Math.round(((now - before) / before) * 100);
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v)}%`;
}

function brandName(s: MarketingTexts, brand: string): string {
  return brand || s.oneAccount;
}

function shortText(text: string, n: number, s: MarketingTexts): string {
  const one = (text || "").split(/\s+/).join(" ").trim();
  if (!one) return s.noCaption;
  return one.length > n ? `${one.slice(0, n)}…` : one;
}

function BrandSelect({ brands, value, onChange }: { brands: string[]; value: string | null; onChange: (v: string) => void }) {
  const { lang } = useMonitor();
  const s = marketingTexts[lang];
  if (brands.length < 2) return null;
  return (
    <select className="st-select" id="mk-brand" value={value ?? ""} onChange={(e) => onChange(e.target.value)} aria-label={s.brand}>
      {brands.map((b) => <option key={b || "-"} value={b}>{brandName(s, b)}</option>)}
    </select>
  );
}

/** When Instagram was read last, whether that went well, and which brands could not be read. */
function SyncLine({ sync }: { sync: MkSync | null }) {
  const { lang } = useMonitor();
  const s = marketingTexts[lang];
  if (sync?.counts?.demo) return <p className="note sl-sync bad" id="mk-sync">{s.syncDemo}</p>;
  if (!sync || (!sync.last_ok_at && !sync.error)) return <p className="note sl-sync bad" id="mk-sync">{s.syncNever}</p>;
  const failed = sync.counts?.failed || [];
  if (sync.ok === false || !sync.last_ok_at) {
    return (
      <p className="note sl-sync bad" id="mk-sync">
        {fill(s.syncFailed, { error: sync.error || "?" })}
        {sync.last_ok_at && <> {s.syncKept} <Ago iso={sync.last_ok_at} /></>}
      </p>
    );
  }
  const [before, after] = s.syncOk.split("{ago}");
  return (
    <p className="note sl-sync" id="mk-sync">
      {before}<Ago iso={sync.last_ok_at} />{after}
      {failed.length > 0 && <> {fill(s.notRead, { brands: failed.join(", ") })}</>}
    </p>
  );
}

function Card({ title, series, children, id }: { title: string; series?: 1 | 2 | 3 | 4; children: ReactNode; id?: string }) {
  return (
    <div className="panel mk-card" id={id}>
      <h3>{series && <span className={`mk-key s${series}`} aria-hidden="true" />}{title}</h3>
      {children}
    </div>
  );
}

const W = 520;
const H = 170;
const LEFT = 52;
const BOTTOM = 20;
const TOP = 10;

/** A line over the days, filled under it; its lowest, middle and highest values on the left, three days below. */
function LineChart({ points, series, id }: { points: Point[]; series: 1 | 2 | 3 | 4; id: string }) {
  if (points.length < 2) return <p className="note">—</p>;
  const values = points.map((p) => p.value);
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const span = hi - lo || 1;
  const x = (i: number) => LEFT + (i / (points.length - 1)) * (W - LEFT - 6);
  const y = (v: number) => TOP + (1 - (v - lo) / span) * (H - TOP - BOTTOM);
  const line = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  const area = `${line} L${x(points.length - 1).toFixed(1)},${H - BOTTOM} L${x(0).toFixed(1)},${H - BOTTOM} Z`;
  const ticks = [hi, lo + span / 2, lo];
  const days = [0, Math.floor((points.length - 1) / 2), points.length - 1];
  return (
    <svg className={`chart mk-line s${series}`} id={id} viewBox={`0 0 ${W} ${H}`} role="img" aria-hidden="true">
      {ticks.map((v, i) => (
        <g key={i}>
          <line className="grid" x1={LEFT} x2={W - 6} y1={y(v)} y2={y(v)} />
          <text className="axis" x={LEFT - 6} y={y(v) + 3} textAnchor="end">{count(Math.round(v))}</text>
        </g>
      ))}
      <path className="area" d={area} />
      <path className="stroke" d={line} />
      {points.map((p, i) => (
        <circle key={p.day} className="hit" cx={x(i)} cy={y(p.value)} r={6} data-tip={`${dm(p.day)} · ${count(p.value)}`} />
      ))}
      {days.map((i) => <text key={i} className="axis" x={x(i)} y={H - 4} textAnchor="middle">{points[i].day.slice(5)}</text>)}
    </svg>
  );
}

/** One bar per item, its length against the largest; the label a link to the post when it has one. */
function BarList({ items, unit, series, id, colors }: {
  items: { key: string; label: string; value: number; link?: string | null; strong?: boolean }[];
  unit: string; series: 1 | 2 | 3; id: string; colors?: (key: string) => string | undefined;
}) {
  const top = Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className="mk-bars" id={id}>
      {items.map((it) => (
        <li key={it.key} className={it.strong ? "strong" : undefined}>
          <span className="mk-bar-label">{it.link ? <a href={it.link} target="_blank" rel="noreferrer">{it.label}</a> : it.label}</span>
          <span className={`mk-bar s${series}${colors?.(it.key) ? ` ${colors(it.key)}` : ""}`}>
            <span style={vars({ w: Math.max(1, Math.round((it.value / top) * 100)) })} />
          </span>
          <b>{count(it.value)}{unit}</b>
        </li>
      ))}
    </ul>
  );
}

function postItems(items: BarItem[], n: number, s: MarketingTexts) {
  return items.map((p, i) => ({ key: `${p.date}-${i}`, label: `${p.date.slice(5, 10)} ${shortText(p.caption, n, s)}`, value: p.value, link: p.link }));
}

function Months({ rows }: { rows: MonthRow[] }) {
  const { lang } = useMonitor();
  const s = marketingTexts[lang];
  if (!rows.length) return null;
  return (
    <Card title={s.months} id="mk-months">
      <div className="scroll-x">
        <table className="table sl-table">
          <thead><tr><th>{s.month}</th><th className="r">{s.days}</th><th className="r">{s.followers}</th><th className="r">{s.reach}</th></tr></thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.month}>
                <td>{s.monthNames[Number(m.month.slice(5, 7)) - 1]} {m.month.slice(0, 4)}</td>
                <td className="r">{m.days}</td><td className="r">{num(m.followers)}</td><td className="r">{count(m.reach)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function CompetitionCards({ c }: { c: Competition }) {
  const { lang } = useMonitor();
  const s = marketingTexts[lang];
  if (!c.accounts.length) {          // the same three places, each saying what it waits for
    return (
      <div className="mk-grid3">
        <Card title={s.rivals} series={1} id="mk-rivals">
          <p className="note">{c.listed && c.failed.length ? fill(s.rivalsFailed, { error: c.failed[0].error }) : s.rivalsNone}</p>
        </Card>
        <Card title={s.topics} id="mk-topics"><p className="note">{s.topicsNone}</p></Card>
        <Card title={s.gaps} id="mk-gaps"><p className="note">{s.gapsNone}</p></Card>
      </div>
    );
  }
  return (
    <div className="mk-grid3">
      <Card title={s.rivals} series={1} id="mk-rivals">
        <BarList id="mk-rival-bars" series={1} unit=""
                 items={c.accounts.map((a) => ({ key: a.username, label: a.ours ? `${s.us} — @${a.username}` : `@${a.username}`,
                                                 value: a.followers || 0, strong: a.ours }))}
                 colors={(key) => (c.accounts.find((a) => a.username === key)?.ours ? undefined : "muted")} />
        <p className="note">{s.rivalsNote}</p>
      </Card>
      <Card title={s.topics} id="mk-topics">
        <div className="scroll-x">
          <table className="table sl-table">
            <thead>
              <tr><th>{s.topic}</th><th className="r"><span className="mk-key s1" aria-hidden="true" />{s.usCol}</th>
                <th className="r"><span className="mk-key muted" aria-hidden="true" />{s.themCol}</th></tr>
            </thead>
            <tbody>
              {c.topics.map((t) => (
                <tr key={t.topic}><td>{t.topic}</td><td className="r mk-us">{t.ours}</td><td className="r">{t.theirs}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
        {c.missing.length > 0 && <p className="note">{fill(s.missing, { list: c.missing.join(", ") })}</p>}
      </Card>
      <Card title={s.gaps} id="mk-gaps">
        <ul className="mk-gaps">
          {c.gaps.map((g, i) => (
            <li key={i}>
              <span className="mk-gap-head">{g.topic} · @{g.username} · {fill(s.gapLikes, { n: num(g.likes) })}</span>
              <span>{g.link ? <a href={g.link} target="_blank" rel="noreferrer">{shortText(g.caption, 160, s)}</a> : shortText(g.caption, 160, s)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

/** The audience as people (each share of today's followers, an estimate): cities, age, then gender — men in the
 *  followers' colour, women in the interest colour, "not said" grey, as the Instagram page has them. */
function AudienceCards({ audience, followers }: { audience: Audience | null | undefined; followers: number | null }) {
  const { lang } = useMonitor();
  const s = marketingTexts[lang];
  if (!audience || !followers || (!audience.age && !audience.gender && !audience.city)) return null;
  const people = (rows?: [string, number][], labels?: Record<string, string>) =>
    (rows || []).map(([name, pct]) => ({ key: name, label: labels?.[name] || name, value: Math.round((pct * followers) / 100) }));
  const card = (title: string, id: string, rows?: [string, number][], labels?: Record<string, string>,
                colors?: (key: string) => string | undefined) => (rows?.length ? (
    <Card title={title} series={1} id={id}>
      <BarList id={`${id}-bars`} series={1} unit="" items={people(rows, labels)} colors={colors} />
      <p className="note">{s.audNote}</p>
    </Card>
  ) : null);
  return (
    <div className="mk-grid3" id="mk-audience">
      {card(s.audCities, "mk-aud-city", audience.city)}
      {card(s.audAge, "mk-aud-age", audience.age)}
      {card(s.audGender, "mk-aud-gender", audience.gender, s.genders, (k) => (k === "F" ? "s2" : k === "M" ? undefined : "muted"))}
    </div>
  );
}

/** When the ad account was read last, and whether that went well. */
function AdsSyncLine({ sync }: { sync: MkSync | null }) {
  const { lang } = useMonitor();
  const s = marketingTexts[lang];
  if (sync?.counts?.demo) return <p className="note sl-sync bad" id="mk-ads-sync">{s.adsDemo}</p>;
  if (!sync || (!sync.last_ok_at && !sync.error)) return <p className="note sl-sync bad" id="mk-ads-sync">{s.adsNever}</p>;
  if (sync.ok === false || !sync.last_ok_at) {
    return <p className="note sl-sync bad" id="mk-ads-sync">{fill(s.adsFailed, { error: sync.error || "?" })}</p>;
  }
  const [before, after] = s.adsOk.split("{ago}");
  return <p className="note sl-sync" id="mk-ads-sync">{before}<Ago iso={sync.last_ok_at} />{after}</p>;
}

function Campaigns({ rows, cur, totals }: { rows: CampaignRow[]; cur: string; totals: AdSums }) {
  const { lang } = useMonitor();
  const s = marketingTexts[lang];
  return (
    <Card title={s.campaigns} id="mk-campaigns">
      {!rows.length ? <p className="note">{s.noCampaigns}</p> : (
        <div className="scroll-x">
          <table className="table sl-table">
            <thead>
              <tr>
                <th>{s.colCampaign}</th><th className="r">{s.colSpend}</th><th className="r">{s.colResult}</th>
                <th className="r">{s.colCost}</th><th className="r">{s.kLeads}</th><th className="r">{s.kConversations}</th>
                <th className="r">{s.colCtr}</th><th className="r">{s.colFreq}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} data-status={c.status}>
                  <td>
                    <span className="mk-camp">{c.name || c.id}</span>{" "}
                    <span className={`chip${c.status === "ACTIVE" ? " ok" : ""}`}>{s.statuses[c.status] || c.status}</span>
                    {c.warnings.length > 0 && <span className="mk-warn">{c.warnings.join("; ")}</span>}
                  </td>
                  <td className="r">{money(c.spend, cur, lang)}</td>
                  <td className="r">{count(c.results)} {s.results[c.result_type] || c.result_type}</td>
                  <td className="r">{money(c.cost_per_result, cur, lang)}</td>
                  <td className="r">{count(c.leads)}</td><td className="r">{count(c.conversations)}</td>
                  <td className="r">{pct(c.ctr_pct)}</td><td className="r">{c.frequency ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {totals.video_views > 0 && <p className="note">{fill(s.videoViews, { n: count(totals.video_views) })}</p>}
    </Card>
  );
}

/** The brand's ad account: the last 30 days (against the 30 before when they are kept), each day, each campaign. */
function AdsSection({ ads }: { ads: AdsBlock | undefined }) {
  const { lang } = useMonitor();
  const s = marketingTexts[lang];
  if (!ads) return null;
  const t = ads.totals;
  const cur = ads.currency || "";
  const prev = ads.previous;
  const vs = (now: number, before: number | undefined) => {
    const v = change(now, before);
    return v ? fill(s.vsBefore, { v }) : null;
  };
  return (
    <section className="mk-section" id="mk-ads">
      <h2 className="section-title">{s.adsTitle}</h2>
      <AdsSyncLine sync={ads.sync} />
      {!t || ads.brand === null ? (ads.sync?.last_ok_at ? <p className="note">{s.adsNone}</p> : null) : (
        <>
          {ads.own === false && <p className="note">{s.adsShared}</p>}
          <div className="kpis mk-kpis" id="mk-ads-kpis">
            <Tile id="mk-a-spend" label={s.kSpend} value={money(t.spend, cur, lang)}
                  sub={vs(t.spend, prev?.spend) ?? fill(s.activeSub, { n: t.active ?? 0 })} />
            <Tile id="mk-a-people" label={s.kPeople} value={num(t.people)} sub={vs(t.people, prev?.people) ?? s.peopleSub} />
            <Tile id="mk-a-person" label={s.kPerPerson} value={money(t.cost_per_person, cur, lang)} sub={s.perPersonSub} />
            <Tile id="mk-a-leads" label={s.kLeads} value={num(t.leads)}
                  sub={t.cost_per_lead !== null ? fill(s.perLead, { v: money(t.cost_per_lead, cur, lang) }) : undefined} />
            <Tile id="mk-a-conv" label={s.kConversations} value={num(t.conversations)}
                  sub={t.cost_per_conversation !== null ? fill(s.perConversation, { v: money(t.cost_per_conversation, cur, lang) }) : undefined} />
            <Tile id="mk-a-clicks" label={s.kClicks} value={num(t.clicks)}
                  sub={t.ctr_pct !== null ? fill(s.ctrSub, { v: t.ctr_pct }) : undefined} />
          </div>
          <div className="grid2">
            <Card title={s.spendDays} series={4}>
              <LineChart id="mk-spend-chart" series={4} points={(ads.days || []).map((d) => ({ day: d.day, value: d.spend }))} />
            </Card>
            <Card title={s.peopleDays} series={2}>
              <LineChart id="mk-people-chart" series={2}
                         points={(ads.days || []).map((d) => ({ day: d.day, value: d.leads + d.conversations }))} />
            </Card>
          </div>
          <Campaigns rows={ads.campaigns || []} cur={cur} totals={t} />
        </>
      )}
    </section>
  );
}

/** The fields a brand still lacks, named as the Brands dialog names them. */
function lacking(fields: string[], s: MarketingTexts): string {
  const label: Record<string, string> = { ig_user_id: s.fIgUserId, ig_token: s.fIgToken, ad_account_id: s.fAdAccount,
    ads_token: s.fAdsToken };
  return fields.map((f) => label[f] || f).join(", ");
}

/** A part the brand has not been given yet: its heading stays, and what it lacks is said instead of its numbers. */
function Lacks({ id, title, text }: { id: string; title?: string; text: string }) {
  return (
    <section className="mk-section" id={id} data-lacks>
      {title && <h2 className="section-title">{title}</h2>}
      <div className="hint-box"><span>{text}</span></div>
    </section>
  );
}

/** The ads part: its numbers, or what the brand lacks for them. */
function AdsPart({ data }: { data: AnalyticsPage }) {
  const { lang } = useMonitor();
  const s = marketingTexts[lang];
  const lacks = data.missing?.ads || [];
  if (lacks.length) return <Lacks id="mk-ads" title={s.adsTitle} text={fill(s.adsLacks, { fields: lacking(lacks, s) })} />;
  return <AdsSection ads={data.ads ?? undefined} />;
}

/* ------------------------------------------------------------------ #marketing-analytics */
export function MarketingAnalyticsView({ active, visit }: ViewProps) {
  const { lang } = useMonitor();
  const s = marketingTexts[lang];
  const [brand, setBrand] = useBrand();
  const q = new URLSearchParams(brand !== null ? { brand } : {}).toString();
  const [again, setAgain] = useState(0);                 // a brand being read: the page asks again until it is there
  const { data } = useSales<AnalyticsPage>("marketing-analytics", "/api/marketing/analytics", q, active, visit + again);
  const waiting = Boolean(active && data?.reading && again < 15);
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setTimeout(() => setAgain((n) => n + 1), 20000);
    return () => window.clearTimeout(timer);
  }, [waiting, again]);
  useEffect(() => setAgain(0), [brand, visit]);
  const t = data?.tiles;
  return (
    <div id="marketing-analytics-page" className="sl-page mk-page">
      <p className="page-lead">{s.analyticsLead}</p>
      {data && <div className="toolbar sl-toolbar mk-toolbar"><BrandSelect brands={data.brands} value={data.brand} onChange={setBrand} /></div>}
      {!data ? <LoadingPanel /> : (
        <>
          <SyncLine sync={data.sync} />
          {!t && data.brand !== null && data.missing ? (
            <>
              <div className="kpis mk-kpis" id="mk-kpis">
                {[s.kFollowers, s.kNewFollowers, s.kReach, s.kViews, s.kLikes, s.kReels].map((label, i) => (
                  <Tile key={i} id={`mk-k-${i}`} label={label} value="—" sub="" />
                ))}
              </div>
              {data.missing.instagram.length
                ? <Lacks id="mk-instagram" text={fill(s.igLacks, { fields: lacking(data.missing.instagram, s) })} />
                : data.reading && <p className="note" id="mk-reading">{fill(s.brandReading, { brand: brandName(s, data.brand) })}</p>}
              <AdsPart data={data} />
            </>
          ) : !t ? <p className="note">{s.noBrand}</p> : (
            <>
              <div className="kpis mk-kpis" id="mk-kpis">
                <Tile id="mk-k-followers" label={s.kFollowers} value={num(t.followers)} sub={t.account} />
                <Tile id="mk-k-new" label={s.kNewFollowers} value={num(t.new_followers)} sub={s.last30} />
                <Tile id="mk-k-reach" label={s.kReach} value={num(t.reach)} sub={s.reachSub} />
                <Tile id="mk-k-views" label={s.kViews} value={num(t.views)} sub={s.viewsSub} />
                <Tile id="mk-k-likes" label={s.kLikes} value={num(t.avg_likes)}
                      sub={fill(typeof t.engagement_pct === "number" ? s.likesSubEr : s.likesSub, { n: t.posts, er: t.engagement_pct ?? 0 })} />
                <Tile id="mk-k-reels" label={s.kReels} value={t.reels_watch ? `${t.reels_watch} s` : "—"}
                      sub={t.video_views ? fill(s.videoViewsSub, { n: count(t.video_views), v: t.videos ?? 0 }) : s.reelsSub} />
              </div>
              <div className="grid2">
                <Card title={s.followersGrowth} series={1}>
                  <LineChart id="mk-followers-chart" points={data.followers_days || []} series={1} />
                  {(data.followers_days || []).some((p) => !p.measured) && <p className="note">{s.followersNote}</p>}
                </Card>
                <Card title={s.dailyReach} series={3}>
                  <LineChart id="mk-reach-chart" points={data.reach_days || []} series={3} />
                </Card>
              </div>
              <div className="grid2">
                <Card title={s.latestLikes} series={2}>
                  <BarList id="mk-likes" series={2} unit={s.likesUnit} items={postItems(data.posts || [], 24, s)} />
                </Card>
                <Card title={s.reelsWatch} series={2}>
                  <BarList id="mk-reels" series={2} unit={s.secUnit} items={postItems(data.reels || [], 22, s)} />
                  <p className="note">{t.reels_watch ? fill(s.reelsNote, { n: t.reels, s: t.reels_watch }) : s.reelsNone}</p>
                </Card>
              </div>
              <AdsPart data={data} />
              {data.competition && <h2 className="section-title">{s.competitionTitle}</h2>}
              {data.competition && <CompetitionCards c={data.competition} />}
              <AudienceCards audience={data.audience} followers={t.followers} />
              <Months rows={data.months || []} />
            </>
          )}
        </>
      )}
    </div>
  );
}
