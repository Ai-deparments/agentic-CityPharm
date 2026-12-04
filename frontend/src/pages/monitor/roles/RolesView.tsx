/* Roles (#roles, people.manage; agentco/apps/pages/services/roles.py through views/roles.py): the roles the owner makes
   for the company's people — whom each role's holders may ask (every agent, chosen departments and agents, or none),
   the approvals they decide and the features that apply to them (Attendance: expected at work, check-in) — each with
   how many hold it. People get roles on the Staff page and on Bot users; a person with several has all they give.
   While the company has no roles, the usual two are offered (Xodim, Rahbar). It loads each time it is opened and when
   the language changes while it is open; every change answers with the whole page again, taken as Bot users takes its
   own (botusers/logic.ts Loads). */
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { fill, type Lang } from "../../../lib/i18n";
import { errorText, LoadingPanel } from "../bits";
import { askNames, Loads, scopeName } from "../botusers/logic";
import { useMonitor, type ViewProps } from "../context";
import { RemoveRoleDialog, RoleDialog } from "./dialogs";
import { featureName, heldBy } from "./logic";
import { rolesTexts } from "./moreTexts";
import type { RoAction, RoDone, Role, RolesPage } from "./types";

export function RolesView({ active, visit }: ViewProps) {
  const { lang, t, server, toast, problem, openModal } = useMonitor();
  const s = rolesTexts[lang];
  const [page, setPage] = useState<RolesPage | null>(null);
  const [busy, setBusy] = useState(false);
  const loads = useRef(new Loads());
  const now = useRef({ lang, active });
  useLayoutEffect(() => {
    now.current = { lang, active };
  });

  const load = useCallback((language: Lang) => {
    const mine = loads.current.start();
    server.get<RolesPage>("/api/roles", language).then((found) => {
      const { newest, fresh } = loads.current.answer(mine);
      if (!newest) return;
      if (fresh) setPage(found);
      problem("roles", null);
    }, (err) => {
      if (!loads.current.answer(mine).newest) return;
      if (!(err instanceof ApiError && err.status === 401)) problem("roles", err);
    });
  }, [server, problem]);

  useEffect(() => {
    if (active) load(lang);
  }, [active, visit, lang, load]);

  /** A change, in the page's language; its answer is the page after it (and the server's sentence). */
  const send = useCallback(async (action: RoAction, body: object) => {
    const sent = loads.current.send();
    const language = now.current.lang;
    const res = await server.post<RoDone>(`/api/roles/${action}`, body, language);
    const coming = loads.current.changed(sent);
    setPage(res.page);
    toast(res.message);
    if (language !== now.current.lang && now.current.active && !coming) load(now.current.lang);
  }, [server, toast, load]);

  if (!page) {
    return <div id="roles-page"><LoadingPanel /></div>;
  }

  const edit = (role: Role | null) => openModal(<RoleDialog role={role} page={page} send={send} />, { wide: true });
  const starter = () => {
    setBusy(true);
    send("starter", {}).catch((err) => toast(errorText(err))).finally(() => setBusy(false));
  };

  const chips = (r: Role): ReactNode[] => {
    const out: ReactNode[] = [];
    if (r.ask.everyone) {
      out.push(<span className="chip ok" data-chip="ask" key="ask">{s.roEveryone}</span>);
    } else {
      const names = askNames(r.ask, page, t);
      if (!names.length) out.push(<span className="chip" data-chip="ask" key="ask">{s.roNobody}</span>);
      names.forEach((n, i) => out.push(<span className="chip" data-chip="ask" key={`a${i}`}>{n}</span>));
    }
    if (r.approver_for.length) {
      out.push(
        <span className="chip appr" data-chip="approves" key="appr">
          {r.approver_for.includes("*") ? s.roApprovesAll
            : fill(s.roApproves, { d: r.approver_for.map((id) => scopeName(page, id)).join(", ") })}
        </span>,
      );
    }
    for (const f of r.features) {
      out.push(<span className="chip ok" data-chip="feature" key={`f${f}`}>
        {featureName(page, f) ?? fill(s.roNotInstalled, { x: f })}
      </span>);
    }
    return out;
  };

  const held = (r: Role): string => {
    const n = heldBy(r);
    if (n === null) return s.roHeldUnknown;
    return n === 0 ? s.roHeldNone : n === 1 ? s.roHeld1 : fill(s.roHeld, { n });
  };

  return (
    <div id="roles-page">
      <p className="page-lead">{s.roLead}</p>
      {page.starter.length > 0 && (
        <div className="panel ro-starter" id="ro-starter">
          <b>{s.roStarterTitle}</b>
          <p className="hint">{s.roStarterLead}</p>
          <ul>
            {page.starter.map((r) => (
              <li key={r.id} data-starter={r.id}>
                <b>{r.label}</b>{" — "}
                {[r.everyone ? s.roEveryone : s.roNobody, r.approvals ? s.roApprovesAll : "",
                  ...r.features.map((f) => featureName(page, f) ?? f)].filter(Boolean).join(" · ")}
              </li>
            ))}
          </ul>
          <button type="button" className="btn small primary" data-ro="starter" disabled={busy} onClick={starter}>
            {s.roStarterAdd}
          </button>
        </div>
      )}
      <div className="toolbar">
        <div className="st-buttons">
          <button type="button" className="btn small primary" data-ro="add" onClick={() => edit(null)}>
            <Icon name="key" className="i sm" />{s.roAdd}
          </button>
        </div>
      </div>
      {page.roles.length ? (
        <div className="panel bu-list" id="ro-list">
          {page.roles.map((r) => (
            <article className="bu-row" data-role-id={r.id} key={r.id}>
              <span className="av st-pin"><Icon name="key" /></span>
              <div className="bu-main">
                <div className="bu-name">
                  <b>{r.label}</b>
                  {r.name.en !== r.name.uz ? <small>{lang === "uz" ? r.name.en : r.name.uz}</small> : null}
                </div>
                <div className="chips bu-chips">{chips(r)}</div>
                <small className="bu-meta" data-held>{held(r)}</small>
              </div>
              <div className="row-actions">
                <button type="button" className="btn small" data-ro="edit" onClick={() => edit(r)}>{s.roEdit}</button>
                <button type="button" className="btn small danger" data-ro="remove"
                        onClick={() => openModal(<RemoveRoleDialog role={r} send={send} />)}>{s.roRemove}</button>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <div className="empty">
          <div className="art"><Icon name="key" /></div>
          <p>{s.roEmpty}</p>
        </div>
      )}
    </div>
  );
}
