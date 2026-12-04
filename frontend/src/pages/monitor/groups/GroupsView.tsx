/* Groups (#groups, people.manage; agentco/apps/pages/services/groups.py through views/groups.py): the Telegram groups
   the company's bots were added to, in the server's order (waiting for approval first). The bot answers in a group
   only once it is approved here, and only with the one department chosen for it (or one agent of that department
   instead of its head). From here a person approves a group or changes its department, blocks it (the bot leaves),
   unblocks it, or removes it from the list; in an approved group it switches an installed package's feature on or off
   (attendance by check-in …). Only the group's title and id are shown, never what was written there.
   It loads each time it is opened and when the language changes while it is open (department names come from the
   server in ?lang=); every change answers with the whole page again, taken as the Bot users view takes its own
   (botusers/logic.ts Loads: a load started before a change was sent no longer brings the older page back; a change
   sent in the other language is loaded again in this one). */
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { fill, type Lang } from "../../../lib/i18n";
import { errorText, LoadingPanel, PersonAvatar } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import { Loads } from "../botusers/logic";
import { ApproveDialog, BlockDialog, RemoveDialog } from "./dialogs";
import { addedText, answersText, groupName, showsBot, STATUS } from "./logic";
import type { GrAction, GrDone, GrGroup, GroupsPage } from "./types";

const TIMES_EVERY = 30000;

export function GroupsView({ active, visit }: ViewProps) {
  const { t, lang, server, toast, problem, openModal, setNavCount } = useMonitor();
  const [page, setPage] = useState<GroupsPage | null>(null);
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set());   // rows whose unblock is on its way
  const loads = useRef(new Loads());                        // which answers count (botusers/logic.ts Loads)
  const now = useRef({ lang, active });                     // for answers that come after a render
  useLayoutEffect(() => {
    now.current = { lang, active };
  });

  const take = useCallback((found: GroupsPage) => {
    setPage(found);
    setNavCount("groups", found.counts.pending);
  }, [setNavCount]);

  const load = useCallback((language: Lang) => {
    const mine = loads.current.start();
    server.get<GroupsPage>("/api/groups", language).then((found) => {
      const { newest, fresh } = loads.current.answer(mine);
      if (!newest) return;
      if (fresh) take(found);
      problem("groups", null);
    }, (err) => {
      if (!loads.current.answer(mine).newest) return;
      if (!(err instanceof ApiError && err.status === 401)) problem("groups", err);
    });
  }, [server, problem, take]);

  useEffect(() => {
    if (active) load(lang);
  }, [active, visit, lang, load]);

  const [, setTick] = useState(0);                          // "added 5 min ago" stays true while the view is open
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setTick((n) => n + 1), TIMES_EVERY);
    return () => window.clearInterval(timer);
  }, [active]);

  /** A change, in the page's language; its answer is the page after it. When the language changed while it was on its
   *  way and no load in the new language is coming, the page is loaded again in it (the department names). */
  const send = useCallback(async (action: GrAction, body: object) => {
    const sent = loads.current.send();
    const language = now.current.lang;
    const res = await server.post<GrDone>(`/api/groups/${action}`, body, language);
    const coming = loads.current.changed(sent);
    take(res.page);
    toast(res.message);
    if (language !== now.current.lang && now.current.active && !coming) load(now.current.lang);
  }, [server, take, toast, load]);

  if (!page) {
    return <div id="groups-page"><LoadingPanel /></div>;
  }

  const unblock = (g: GrGroup) => {
    setBusy((old) => new Set(old).add(g.key));
    send("unblock", { chat: g.chat, front: g.front })
      .catch((err) => toast(errorText(err)))
      .finally(() => setBusy((old) => {
        const next = new Set(old);
        next.delete(g.key);
        return next;
      }));
  };
  /** A package's feature on or off in an approved group, at once (the row's buttons wait meanwhile). */
  const toggle = (g: GrGroup, feature: string, on: boolean) => {
    setBusy((old) => new Set(old).add(g.key));
    send("feature", { chat: g.chat, front: g.front, feature, on })
      .catch((err) => toast(errorText(err)))
      .finally(() => setBusy((old) => {
        const next = new Set(old);
        next.delete(g.key);
        return next;
      }));
  };
  const approve = (g: GrGroup) => openModal(<ApproveDialog group={g} page={page} send={send} />, { wide: true });
  const block = (g: GrGroup) => openModal(<BlockDialog group={g} send={send} />);
  const remove = (g: GrGroup) => openModal(<RemoveDialog group={g} send={send} />);

  const actions = (g: GrGroup): ReactNode => {
    const wait = busy.has(g.key);
    const removeButton = g.source === "groups" && (
      <button type="button" className="btn small danger" data-gr="remove" disabled={wait} onClick={() => remove(g)}>
        {t.grRemove}
      </button>
    );
    switch (g.status) {
      case "pending":
        return (
          <>
            <button type="button" className="btn small primary" data-gr="approve" onClick={() => approve(g)}>
              <Icon name="check" className="i sm" />{t.grApprove}
            </button>
            <button type="button" className="btn small" data-gr="block" onClick={() => block(g)}>{t.grBlock}</button>
          </>
        );
      case "approved":
        return (
          <>
            {(page.features ?? []).map((f) => {
              const on = Boolean(g.features?.[f.id]);
              return (
                <button key={f.id} type="button" className="btn small" data-gr="feature" data-feature={f.id}
                  aria-pressed={on} disabled={wait} onClick={() => toggle(g, f.id, !on)}>
                  {fill(on ? t.grFeatureOff : t.grFeatureOn, { feature: f.name })}
                </button>
              );
            })}
            <button type="button" className="btn small" data-gr="change" onClick={() => approve(g)}>{t.grChange}</button>
            <button type="button" className="btn small" data-gr="block" onClick={() => block(g)}>{t.grBlock}</button>
            {removeButton}
          </>
        );
      case "blocked":
        return (
          <>
            <button type="button" className="btn small" data-gr="unblock" disabled={wait} onClick={() => unblock(g)}>
              {t.grUnblock}
            </button>
            {removeButton}
          </>
        );
      default:
        return removeButton;
    }
  };

  return (
    <div id="groups-page">
      <p className="page-lead">{t.grLead}</p>
      {page.groups.length ? (
        <>
          <div className="hint-box bu-tip">
            <Icon name="telegram" className="i sm" />
            <span>{t.grTip}</span>
          </div>
          <div className="panel bu-list">
            {page.groups.map((g) => <Row key={g.key} group={g} page={page} actions={actions(g)} />)}
          </div>
        </>
      ) : (
        <div className="empty">
          <div className="art"><Icon name="chat" /></div>
          <p>{t.grEmpty}</p>
        </div>
      )}
    </div>
  );
}

/** One group: its initials, its title and id, its chips (status, linked in setup, its bot, who answers there), who
 *  added the bot and when, and the buttons. */
function Row({ group: g, page, actions }: { group: GrGroup; page: GroupsPage; actions: ReactNode }) {
  const { t, f } = useMonitor();
  const name = groupName(g, t);
  const added = addedText(g, t, f);
  return (
    <article className="bu-row" data-group-key={g.key}>
      <PersonAvatar person={{ name }} />
      <div className="bu-main">
        <div className="bu-name"><b>{name}</b></div>
        <div className="bu-account">
          <span className="bu-id">{fill(t.buId, { id: g.chat })}</span>
        </div>
        <div className="chips bu-chips">
          <span className={STATUS[g.status].cls}>{t[STATUS[g.status].text] as string}</span>
          {g.source === "setup" && <span className="chip">{t.grSetup}</span>}
          {showsBot(g, page) && <span className="chip">{fill(t.grBot, { bot: g.front_label || g.front })}</span>}
          {g.status === "approved" && g.department && <span className="chip">{answersText(g, t)}</span>}
          {g.status === "approved" && (page.features ?? []).filter((ft) => g.features?.[ft.id]).map((ft) => (
            <span key={ft.id} className="chip ok" data-feature={ft.id}>{fill(t.grFeatureChip, { feature: ft.name })}</span>
          ))}
        </div>
        {added ? <small className="bu-meta">{added}</small> : null}
      </div>
      <div className="row-actions">{actions}</div>
    </article>
  );
}
