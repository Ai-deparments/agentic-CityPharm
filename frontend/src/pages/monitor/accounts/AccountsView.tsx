/* Web accounts (#accounts, permission users.manage; monitor.js loadAccounts, renderAccounts, accountAction): the staff
   who sign in to these pages — their roles, status, last sign-in and live sessions — with adding an account, changing
   its role or the departments it sees, resetting its password, signing it out everywhere, and disabling or enabling
   it (accounts are never deleted); below, every role with what it allows and every permission. Read again on every visit, and in a new
   language (the permissions' descriptions come from the server, in the language asked). */
import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { ApiError } from "../../../lib/api";
import { fill } from "../../../lib/i18n";
import { Ago, errorText, LoadingPanel, PersonAvatar } from "../bits";
import { useMonitor, type ViewProps } from "../context";
import { AddAccountDialog, DepartmentsDialog, DisableDialog, ResetDialog, RoleDialog } from "./dialogs";
import { moreTexts } from "./moreTexts";
import { chipClass, roleAbout, roleName } from "./roles";
import type { AccountRow, RoleRow, RolesAnswer, SignedOutAnswer, UsersAnswer } from "./types";

type Act = "role" | "departments" | "reset" | "signout" | "disable" | "enable";

const NO_ROLES: RoleRow[] = [];

export function AccountsView({ active, visit }: ViewProps) {
  const { lang, t, f, me, meta, server, problem, openModal, toast } = useMonitor();
  const more = moreTexts[lang];
  const [accounts, setAccounts] = useState<AccountRow[] | null>(null);
  const [roles, setRoles] = useState<RolesAnswer | null>(null);
  const [failed, setFailed] = useState(false);            // the load failed: no skeleton under the banner
  const [busy, setBusy] = useState<ReadonlySet<string>>(() => new Set());   // "<id>:signout", "<id>:enable"
  const langNow = useRef(lang);
  const latest = useRef(0);

  /* Both lists together: when one fails, both stay as they were. Only the latest load's answer is shown. The roles
     in the page's language (their permissions' descriptions are the server's words); the accounts without one, as
     before (the server would only use it for a refusal's sentence). */
  const load = useCallback(async () => {
    const mine = ++latest.current;
    const asked = langNow.current;
    setFailed(false);
    try {
      const [users, found] = await Promise.all([
        server.get<UsersAnswer>("/api/auth/users"),
        server.get<RolesAnswer>("/api/auth/roles", asked),
      ]);
      if (mine !== latest.current) return;
      setAccounts(Array.isArray(users?.users) ? users.users : []);
      setRoles(found);
      problem("accounts", null);
    } catch (err) {
      if (mine !== latest.current) return;
      setFailed(true);
      if (!(err instanceof ApiError && err.status === 401)) problem("accounts", err);   // a 401 signs in again
    }
  }, [server, problem]);
  const reload = useCallback(() => void load(), [load]);

  useEffect(() => {
    langNow.current = lang;
  }, [lang]);
  useEffect(() => {
    if (active) void load();
  }, [active, visit, lang, load]);

  const roleList = Array.isArray(roles?.roles) ? roles.roles : NO_ROLES;

  /* Sign out and Enable act at once (no dialog); a refusal is a toast. The button waits for its answer, so a double
     click sends once. */
  async function quick(user: AccountRow, what: "signout" | "enable") {
    const key = `${user.id}:${what}`;
    setBusy((old) => new Set(old).add(key));
    try {
      if (what === "signout") {
        const res = await server.post<SignedOutAnswer>(`/api/auth/users/${user.id}/signout`, {}, lang);
        const n = res?.ended ?? 0;
        toast(n === 1 ? more.signedOutN1 : fill(t.signedOutN, { n }));
      } else {
        await server.post(`/api/auth/users/${user.id}`, { status: "active" }, lang);
      }
      reload();
    } catch (err) {
      toast(errorText(err));
    } finally {
      setBusy((old) => {
        const next = new Set(old);
        next.delete(key);
        return next;
      });
    }
  }

  function act(what: Act, user: AccountRow) {
    if (what === "role") openModal(<RoleDialog user={user} roles={roleList} reload={reload} />);
    else if (what === "departments") openModal(<DepartmentsDialog user={user} reload={reload} />);
    else if (what === "reset") openModal(<ResetDialog user={user} reload={reload} />);
    else if (what === "disable") openModal(<DisableDialog user={user} reload={reload} />);
    else void quick(user, what);
  }

  if (!accounts) return <div id="accounts-page">{failed ? null : <LoadingPanel />}</div>;

  const perms = roles?.permissions ?? {};
  const deptName = (id: string) => meta?.departments.find((d) => d.id === id)?.name ?? id;
  return (
    <div id="accounts-page">
      <div className="toolbar">
        <span className="count">{accounts.length === 1 ? more.peopleCount1 : fill(t.peopleCount, { n: accounts.length })}</span>
        <button type="button" className="btn primary" id="add-account"
                onClick={() => openModal(<AddAccountDialog roles={roleList} reload={reload} />)}>
          <Icon name="people" />{t.addAccount}
        </button>
      </div>
      <div className="panel">
        <div className="scroll-x">
          <table className="table phone-cards">
            <thead>
              <tr>
                <th>{t.acName}</th>
                <th>{t.acRoles}</th>
                <th>{more.deptHead}</th>
                <th>{t.acStatus}</th>
                <th>{t.acLast}</th>
                <th className="r">{t.acSessions}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {accounts.map((u) => {
                const self = me?.id === u.id;
                const off = u.status !== "active";
                const button = (what: Act, label: string, danger = false) => (
                  <button type="button" className={danger ? "btn small danger" : "btn small"} data-act={what}
                          disabled={busy.has(`${u.id}:${what}`)} onClick={() => act(what, u)}>
                    {label}
                  </button>
                );
                return (
                  <tr key={u.id} className={off ? "disabled" : undefined} data-user={u.id}>
                    <td>
                      <div className="acct-name">
                        <PersonAvatar person={{ name: u.display_name }} size="sm" />
                        <span>
                          <b>{u.display_name}{self && <>{" "}<span className="chip">{t.you}</span></>}</b>
                          <small>{u.username}{u.email ? ` · ${u.email}` : ""}</small>
                        </span>
                      </div>
                    </td>
                    <td data-label={t.acRoles}>
                      <div className="chips">
                        {(u.roles || []).map((r) => <span key={r} className={chipClass(r)}>{roleName(t, roleList, r)}</span>)}
                      </div>
                    </td>
                    <td data-label={more.deptHead}>
                      <div className="chips" data-depts={u.departments ? u.departments.join(" ") : "all"}>
                        {u.departments
                          ? u.departments.map((d) => <span key={d} className="chip">{deptName(d)}</span>)
                          : <span className="chip">{more.deptEvery}</span>}
                      </div>
                    </td>
                    <td data-label={t.acStatus}><span className={off ? "chip off" : "chip"}>{off ? t.disabled : t.active}</span></td>
                    <td data-label={t.acLast}>
                      {u.last_login_at
                        ? <span title={f.full(u.last_login_at)}><Ago iso={u.last_login_at} /></span>
                        : t.never}
                    </td>
                    <td className="r" data-label={t.acSessions}>{f.num(u.sessions)}</td>
                    <td className="acts">
                      <div className="row-actions">
                        {button("role", t.rolesBtn)}
                        {button("departments", more.deptBtn)}
                        {/* on your own row too: ResetDialog keeps your new one-time password on screen until you close it */}
                        {button("reset", t.resetBtn)}
                        {u.sessions > 0 && !self && button("signout", t.signOutBtn)}
                        {!self && (off ? button("enable", t.enableBtn) : button("disable", t.disableBtn, true))}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
      <div className="panel">
        <h3>{t.rolesTitle}</h3>
        <p className="lead">{t.rolesLead}</p>
        <div className="perm-list">
          {roleList.map((r) => (
            <div className="perm" key={r.key}>
              <b>{roleName(t, roleList, r.key)}</b>{" "}<span className="chip">{f.num(r.members)}</span>
              <div className="note">{roleAbout(t, r)}</div>
              <div className="chips">{(r.permissions || []).map((x) => <code key={x}>{x}</code>)}</div>
            </div>
          ))}
        </div>
        <div className="section-title">{t.permsTitle}</div>
        <div className="perm-list">
          {Object.entries(perms).map(([key, about]) => (
            <div className="perm" key={key}><code>{key}</code><div>{about}</div></div>
          ))}
        </div>
      </div>
    </div>
  );
}
