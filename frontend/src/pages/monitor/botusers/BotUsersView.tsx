/* Bot users (#botusers, people.manage; agentco/apps/pages/services/people.py through views/people.py): everyone who wrote to one of the
   company's Telegram bots in a private chat, in three tabs — Waiting (no access, not hidden), With access (company.yaml
   `people:`) and Hidden ("not ours"). From here a person gives access, changes or takes it away, hides an account or
   puts it back on the waiting list. Only the Telegram identity is shown, never what they wrote.
   It loads each time it is opened and when the language changes while it is open (department names come from the
   server in ?lang=); every change answers with the whole page again (a load started before the change was sent no
   longer brings the older page back; a change sent in the other language is loaded again in this one). The tab and
   the search stay while the page lives. The old page: monitor.js loadBotUsers … buAction. */
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { fill, type Lang } from "../../../lib/i18n";
import { errorText, LoadingPanel, PersonAvatar } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import type { MonitorKey } from "../texts";
import { ChangeDialog, GrantDialog, OwnerAutoDialog, OwnerChangeDialog, RemoveDialog } from "./dialogs";
import { askNames, buName, frontLabels, Loads, roleNames, scopeName, seenText, shownRows } from "./logic";
import { Account } from "./parts";
import {
  TABS, type BotUsersPage, type BuAction, type BuContact, type BuDone, type BuMember, type BuRow, type BuTab,
} from "./types";

const TAB_TEXT: Record<BuTab, MonitorKey> = { waiting: "buWaiting", members: "buMembers", hidden: "buHidden" };
const EMPTY_TEXT: Record<BuTab, MonitorKey> = { waiting: "buEmptyWaiting", members: "buEmptyMembers", hidden: "buEmptyHidden" };
const TIMES_EVERY = 30000;

export function BotUsersView({ active, visit }: ViewProps) {
  const { t, f, lang, server, toast, problem, openModal, setNavCount } = useMonitor();
  const [page, setPage] = useState<BotUsersPage | null>(null);
  const [tab, setTab] = useState<BuTab | null>(null);       // chosen once (Waiting if anyone waits), then the person's
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set());   // rows whose hide or show is on its way
  const loads = useRef(new Loads());                        // which answers count (logic.ts Loads)
  const now = useRef({ lang, active });                     // for answers that come after a render
  useLayoutEffect(() => {
    now.current = { lang, active };
  });

  const take = useCallback((found: BotUsersPage) => {
    setPage(found);
    setTab((old) => old ?? (found.counts.waiting ? "waiting" : "members"));
    setNavCount("waiting", found.counts.waiting);
  }, [setNavCount]);

  const load = useCallback((language: Lang) => {
    const mine = loads.current.start();
    server.get<BotUsersPage>("/api/people", language).then((found) => {
      const { newest, fresh } = loads.current.answer(mine);
      if (!newest) return;
      if (fresh) take(found);
      problem("botusers", null);
    }, (err) => {
      if (!loads.current.answer(mine).newest) return;
      if (!(err instanceof ApiError && err.status === 401)) problem("botusers", err);
    });
  }, [server, problem, take]);

  useEffect(() => {
    if (active) load(lang);
  }, [active, visit, lang, load]);

  const [, setTick] = useState(0);                          // "last 5 min ago" stays true while the view is open
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setTick((n) => n + 1), TIMES_EVERY);
    return () => window.clearInterval(timer);
  }, [active]);

  /** A change, in the page's language; its answer is the page after it. When the language changed while it was on its
   *  way and no load in the new language is coming, the page is loaded again in it (the department names). */
  const send = useCallback(async (action: BuAction, body: object) => {
    const sent = loads.current.send();
    const language = now.current.lang;
    const res = await server.post<BuDone>(`/api/people/${action}`, body, language);
    const coming = loads.current.changed(sent);
    take(res.page);
    toast(res.message);
    if (language !== now.current.lang && now.current.active && !coming) load(now.current.lang);
  }, [server, take, toast, load]);

  if (!page || !tab) {
    return <div id="botusers-page"><LoadingPanel /></div>;
  }

  const flip = (act: "hide" | "show", row: BuContact) => {
    setBusy((old) => new Set(old).add(row.key));
    send(act, { telegram_id: row.telegram_id })
      .catch((err) => toast(errorText(err)))
      .finally(() => setBusy((old) => {
        const next = new Set(old);
        next.delete(row.key);
        return next;
      }));
  };
  const grant = (row: BuContact) => openModal(<GrantDialog row={row} page={page} send={send} />, { wide: true });
  const change = (row: BuMember) => openModal(<ChangeDialog row={row} page={page} send={send} />, { wide: true });
  const remove = (row: BuMember) => openModal(<RemoveDialog row={row} send={send} />);
  const ownerAuto = (row: BuMember) => openModal(<OwnerAutoDialog row={row} page={page} send={send} />, { wide: true });
  const ownerChange = (row: BuMember) => openModal(<OwnerChangeDialog row={row} page={page} send={send} />);

  const memberChips = (m: BuMember): ReactNode[] => {
    const chips: ReactNode[] = m.owner
      ? [<span className="chip owner" key="owner">{t.buOwner}</span>]
      : roleNames(m.roles, page).map((n, i) => <span className="chip ok" data-chip="role" key={`r${i}`}>{n}</span>)
        .concat(askNames(m.ask, page, t).map((n, i) => <span className="chip" key={`a${i}`}>{n}</span>));
    if (m.source === "staff") chips.push(<span className="chip" data-chip="staff" key="staff">{t.buFromStaff}</span>);
    if (!m.owner && m.approver_for.length) {
      chips.push(
        <span className="chip appr" key="appr">
          {fill(t.buApproves, { d: m.approver_for.map((id) => scopeName(page, id)).join(", ") })}
        </span>,
      );
    }
    if (m.auto_approve?.length) {
      chips.push(
        <span className="chip appr" data-chip="auto" key="auto">
          {fill(t.buAutoChip, { d: m.auto_approve.includes("*") ? t.buAutoAll
            : m.auto_approve.map((id) => scopeName(page, id)).join(", ") })}
        </span>,
      );
    }
    if (m.fronts) chips.push(<span className="chip" key="bots">{fill(t.buBots, { b: frontLabels(m.fronts, page) })}</span>);
    return chips;
  };

  const query = q.trim();
  const rows: BuRow[] = shownRows<BuRow>(page[tab], q);
  let body: ReactNode;
  if (rows.length) {
    body = (
      <div className="panel bu-list">
        {withKeys(rows).map(([key, r]) => {
          const wait = busy.has(r.key);
          let extra: ReactNode = null;
          let actions: ReactNode = null;
          if (tab === "waiting") {
            const c = r as BuContact;
            actions = (
              <>
                <button type="button" className="btn small primary" data-bu="grant" disabled={wait} onClick={() => grant(c)}>
                  <Icon name="adduser" className="i sm" />{t.buGrant}
                </button>
                <button type="button" className="btn small" data-bu="hide" disabled={wait} onClick={() => flip("hide", c)}>
                  {t.buHide}
                </button>
              </>
            );
          } else if (tab === "hidden") {
            const c = r as BuContact;
            extra = c.hidden_at
              ? <small className="bu-meta">{fill(t.buHiddenBy, { who: c.hidden_by || "—", ago: f.ago(c.hidden_at) })}</small>
              : null;
            actions = (
              <button type="button" className="btn small" data-bu="show" disabled={wait} onClick={() => flip("show", c)}>
                {t.buShow}
              </button>
            );
          } else {
            const m = r as BuMember;
            extra = <div className="chips bu-chips">{memberChips(m)}</div>;
            if (m.owner && m.source !== "staff") {                   // the owner: only what runs without the button
              actions = (
                <>
                  <button type="button" className="btn small" data-bu="auto" onClick={() => ownerAuto(m)}>{t.buOwnerAuto}</button>
                  {page.can_owner ? (
                    <button type="button" className="btn small" data-bu="owner" onClick={() => ownerChange(m)}>{t.buOwnerChange}</button>
                  ) : null}
                </>
              );
            } else if (!m.owner && m.source !== "staff") {           // staff: their roles are given on the Staff page
              actions = (
                <>
                  <button type="button" className="btn small" data-bu="change" onClick={() => change(m)}>{t.buChange}</button>
                  <button type="button" className="btn small danger" data-bu="remove" onClick={() => remove(m)}>{t.buRemove}</button>
                </>
              );
            }
          }
          return <Row key={key} row={r} tab={tab} extra={extra} actions={actions} />;
        })}
      </div>
    );
  } else if (query) {
    body = <div className="empty"><p>{fill(t.buNoMatch, { q: query })}</p></div>;
  } else {
    body = (
      <div className="empty">
        <div className="art"><Icon name="adduser" /></div>
        <p>{t[EMPTY_TEXT[tab]] as string}</p>
      </div>
    );
  }

  return (
    <div id="botusers-page">
      <p className="page-lead">{t.buLead}</p>
      <div className="toolbar">
        <label className="field">
          <span className="sr">{t.buSearch}</span>
          <Icon name="search" />
          <input id="bu-q" type="search" autoComplete="off" spellCheck={false} placeholder={t.buSearch} value={q}
                 onChange={(e) => setQ(e.target.value)} />
        </label>
        <div className="seg" id="bu-tabs" role="group">
          {TABS.map((k) => (
            <button type="button" key={k} data-bu-tab={k} className={k === tab ? "on" : ""} aria-pressed={k === tab}
                    onClick={() => setTab(k)}>
              {t[TAB_TEXT[k]] as string}{" "}<span className="bu-n">{f.num(page.counts[k])}</span>
            </button>
          ))}
        </div>
      </div>
      <div id="bu-list">
        {tab === "waiting" && (
          <div className="hint-box bu-tip">
            <Icon name="telegram" className="i sm" />
            <span>{t.buTip}</span>
          </div>
        )}
        {body}
      </div>
    </div>
  );
}

/** One account: avatar, name (on With access: role and Telegram name beside it), the Telegram account (and a warning
 *  when the name is someone else's too), how they wrote, what the tab adds, and the buttons. */
function Row({ row, tab, extra, actions }: { row: BuRow; tab: BuTab; extra: ReactNode; actions: ReactNode }) {
  const { t, f } = useMonitor();
  const name = buName(row, t);
  const sub = tab === "members" && "role" in row
    ? [row.role, row.tg_name && row.tg_name !== row.name ? row.tg_name : ""].filter(Boolean).join(" · ")
    : "";
  const seen = seenText(row, t, f);
  return (
    <article className="bu-row" data-bu-key={row.key}>
      <PersonAvatar person={{ name }} />
      <div className="bu-main">
        <div className="bu-name"><b>{name}</b>{sub ? <small>{sub}</small> : null}</div>
        <div className="bu-account">
          <Account row={row} />
          {"same_name" in row && row.same_name ? <span className="mini err">{t.buSameName}</span> : null}
        </div>
        {seen ? <small className="bu-meta">{seen}</small> : null}
        {extra}
      </div>
      <div className="row-actions">{actions}</div>
    </article>
  );
}

/** React keys for the rows: their key, made unique (two members without a Telegram ID and with the same name share
 *  one). */
function withKeys<R extends BuRow>(rows: R[]): [string, R][] {
  const seen = new Map<string, number>();
  return rows.map((r) => {
    const n = seen.get(r.key) ?? 0;
    seen.set(r.key, n + 1);
    return [n ? `${r.key}#${n}` : r.key, r];
  });
}
