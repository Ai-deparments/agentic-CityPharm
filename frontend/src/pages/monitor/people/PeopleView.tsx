/* People (#people): everyone who uses the company — members, guests in linked groups, apps — with what they did in the
   range, and the company.yaml members who have never written. A card shows Live with only that person's questions.
   As the old page drew it (monitor.js loadPeople, renderPeople): the search and the order stay while the page lives
   (not in the address), and work on what is held, without asking the server again. A card is drawn again only when
   what it shows changes (a new answer, the language; the search and the order only add, drop or move cards): not on
   the stream's events or the KPIs, which change the monitor's context all day (the old page did no work here for
   them). */
import { memo, useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { Ago, PersonAvatar, useTick, vars } from "../bits";
import { type Monitor, type ViewProps, useMonitor } from "../context";
import { hue } from "../format";
import type { MonitorTexts } from "../texts";
import { findPeople, isActive, type PeopleResponse, type PeopleSort, type PersonRow, SORTS, sortPeople, subLine } from "./people";
import { useRangeData } from "./useRangeData";

type Format = Monitor["f"];
type ShowPerson = (id: number, name: string) => void;

export function PeopleView({ active, visit }: ViewProps) {
  const { t, f, meta, filter } = useMonitor();
  const { data, failed } = useRangeData<PeopleResponse>("people", "/api/monitor/people", active, visit);
  const latest = useRef(filter);                        // filter() is a new function whenever the KPIs load
  useLayoutEffect(() => {
    latest.current = filter;
  });
  const pick = useCallback<ShowPerson>((id, name) => latest.current("person", id, name), []);
  const sub = meta?.provider === "claude-code";         // no money on the subscription
  const [typed, setTyped] = useState("");
  const [sort, setSort] = useState<PeopleSort>("active");
  const list = useMemo(() => (data ? sortPeople(findPeople(data.people, typed), sort) : null), [data, typed, sort]);
  const label: Record<PeopleSort, string> = { active: t.mostActive, recent: t.recent, name: t.byName };
  return (
    <>
      <div className="toolbar">
        <label className="field">
          <span className="sr">{t.findPerson}</span>
          <Icon name="search" />
          <input id="people-q" type="search" autoComplete="off" spellCheck={false} placeholder={t.findPerson}
                 value={typed} onChange={(e) => setTyped(e.target.value)} />
        </label>
        <div className="seg" id="people-sort">
          {SORTS.map((s) => (
            <button key={s} type="button" data-sort={s} className={sort === s ? "on" : undefined} aria-pressed={sort === s}
                    onClick={() => setSort(s)}>
              {label[s]}
            </button>
          ))}
        </div>
        <span className="count" id="people-count">{list ? fill(t.peopleCount, { n: list.length }) : ""}</span>
      </div>
      <div id="people-page">
        {list ? <PeoplePage list={list} t={t} f={f} sub={sub} pick={pick} /> : !failed && <Skeleton />}
      </div>
    </>
  );
}

function Skeleton() {
  return (
    <div className="people">
      {Array.from({ length: 6 }, (_, i) => (
        <div className="person" key={i}>
          <div className="sk l1" />
          <div className="sk l2" />
          <div className="sk l3" />
        </div>
      ))}
    </div>
  );
}

interface Drawn {
  t: MonitorTexts;
  f: Format;
  /** On the subscription (provider claude-code): no money. */
  sub: boolean;
  /** Live with only this person's questions. */
  pick: ShowPerson;
}

/** The active people, then those not active in the range under their own title; "Nothing matches" when nobody is left. */
const PeoplePage = memo(function PeoplePage({ list, ...drawn }: { list: PersonRow[] } & Drawn) {
  const { t, f } = drawn;
  const active = list.filter(isActive);
  const quiet = list.filter((p) => !isActive(p));
  return (
    <>
      <div className="people">{active.map((p) => <PersonCard key={keyOf(p)} p={p} {...drawn} />)}</div>
      {quiet.length > 0 && (
        <>
          <div className="section-title">{`${t.quietTitle} · ${f.num(quiet.length)}`}</div>
          <div className="people">{quiet.map((p) => <PersonCard key={keyOf(p)} p={p} {...drawn} />)}</div>
        </>
      )}
      {!list.length && (
        <div className="empty">
          <div className="art"><Icon name="people" /></div>
          <h3>{t.noMatchTitle}</h3>
        </div>
      )}
    </>
  );
});

function keyOf(p: PersonRow): string {
  return p.id !== null ? `id:${p.id}` : `name:${p.name}`;
}

const PersonCard = memo(function PersonCard({ p, t, f, sub, pick }: { p: PersonRow } & Drawn) {
  const quiet = !isActive(p);
  const depts = Object.entries(p.departments || {}).sort((a, b) => b[1] - a[1]);
  const total = depts.reduce((sum, [, n]) => sum + n, 0);
  const colour = (d: string) => f.deptById(d).color || hue(d);
  const spent = Boolean(p.cost) && !sub;
  const id = p.id;
  return (
    <button type="button" className={quiet ? "person quiet" : "person"} disabled={id === null}
            onClick={id === null ? undefined : () => pick(id, p.name)}>
      {p.flagged > 0 && <span className="flag flagged"><Icon name="flag" className="i sm" />{f.num(p.flagged)}</span>}
      <div className="top">
        <PersonAvatar person={p} />
        <div>
          <b>{p.name}{p.owner && <> <span className="tag owner">{t.owner}</span></>}</b>
          <small>{subLine(p, t)}</small>
        </div>
      </div>
      {quiet ? (
        <div className="note">{p.last_at ? <LastSeen iso={p.last_at} t={t} f={f} /> : t.neverWrote}</div>
      ) : (
        <>
          <div className="nums">
            <div><b>{f.num(p.questions)}</b><small>{t.questionsN}</small></div>
            <div><b>{f.num(p.refused)}</b><small>{t.refusedN}</small></div>
            <div><b>{spent ? f.money(p.cost) : f.num(p.flagged)}</b><small>{spent ? t.spentN : t.flaggedN}</small></div>
          </div>
          {total > 0 && (
            <div>
              <div className="stack">
                {depts.map(([d, n]) => <i key={d} style={vars({ c: colour(d), w: ((n / total) * 100).toFixed(1) })} />)}
              </div>
              <div className="legend">
                {depts.slice(0, 3).map(([d, n]) => (
                  <span key={d} style={vars({ c: colour(d) })}>{`${f.deptById(d).name} ${Math.round((n / total) * 100)}%`}</span>
                ))}
              </div>
            </div>
          )}
          <div className="bottom">
            {p.last_at && <><Icon name="clock" className="i sm" /><span><Ago iso={p.last_at} /></span></>}
            <span className="go">{t.seeQuestions} <Icon name="right" className="i sm" /></span>
          </div>
        </>
      )}
    </button>
  );
});

/** "Last seen 5 min ago", kept up to date like the active cards' time. */
function LastSeen({ iso, t, f }: { iso: string; t: MonitorTexts; f: Format }) {
  useTick(30000);
  return <>{fill(t.lastSeen, { t: f.ago(iso) })}</>;
}
