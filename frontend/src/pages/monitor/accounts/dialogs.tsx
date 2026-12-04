/* The web accounts' dialogs (monitor.js addAccountDialog, accountAction, rolePicker, showTemporary): add an account,
   change its role or the departments it sees, reset its password or disable it — a refusal shows in the dialog's own
   box, in the page's language — and the one-time password, shown once and kept nowhere. */
import { useEffect, useRef, useState } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { useMonitor } from "../context";
import { ConfirmDialog, DialogForm, InputRow } from "../Modal";
import { moreTexts } from "./moreTexts";
import { chosenRole, roleAbout, roleName } from "./roles";
import type { AccountRow, CreatedAnswer, ResetAnswer, RoleRow } from "./types";

/** Whether this dialog is still the one on the page: an answer that comes after it was closed (and perhaps another
 *  opened) must not close whatever is there now. */
function useStillOpen() {
  const open = useRef(false);
  useEffect(() => {
    open.current = true;
    return () => {
      open.current = false;
    };
  }, []);
  return open;
}

function field(form: HTMLFormElement, id: string): string {
  return form.querySelector<HTMLInputElement>(`#${id}`)?.value ?? "";
}

function checkedRole(form: HTMLFormElement): string | undefined {
  return form.querySelector<HTMLInputElement>("input[name=role]:checked")?.value;
}

/** One radio per role, in the server's order, each with what it allows: an account gets one role here. A choice is
 *  required, so a dialog never sends "no role" (the server's refusal named a role "none"). */
export function RolePicker({ roles, current }: { roles: RoleRow[]; current: string[] }) {
  const { t } = useMonitor();
  const chosen = chosenRole(roles, current);
  return (
    <div className="roles-pick">
      {roles.map((r) => (
        <label className="role-opt" key={r.key}>
          <input type="radio" name="role" value={r.key} defaultChecked={r.key === chosen} required />
          <b>{roleName(t, roles, r.key)}</b>
          <small>{roleAbout(t, r)}</small>
        </label>
      ))}
    </div>
  );
}

/** Every department, or only the ones ticked (docs/web-access.md → Departments): the account then keeps of its role
 *  only those departments' conversations and pages. The departments are the company's, as the menu lists them. */
export function DeptPicker({ current }: { current: string[] | null | undefined }) {
  const { lang, meta } = useMonitor();
  const more = moreTexts[lang];
  const [only, setOnly] = useState(Boolean(current));
  return (
    <fieldset className="roles-pick dept-pick">
      <legend>{more.deptHead}</legend>
      <label className="role-opt">
        <input type="checkbox" name="dept-limit" checked={only} onChange={(e) => setOnly(e.currentTarget.checked)} />
        <b>{more.deptOnly}</b>
        <small>{more.deptOnlyAbout}</small>
      </label>
      {only && (
        <div className="dept-list">
          {(meta?.departments ?? []).map((d) => (
            <label key={d.id}>
              <input type="checkbox" name="dept" value={d.id} defaultChecked={Boolean(current?.includes(d.id))} />
              <span>{d.name}</span>
            </label>
          ))}
        </div>
      )}
    </fieldset>
  );
}

/** What DeptPicker says: null for every department, else the ids ticked (an error with `none` when none is: the
 *  server would read an empty list as every department). */
function chosenDepartments(form: HTMLFormElement, none: string): string[] | null {
  if (!form.querySelector<HTMLInputElement>("input[name=dept-limit]")?.checked) return null;
  const ticked = Array.from(form.querySelectorAll<HTMLInputElement>("input[name=dept]:checked"), (i) => i.value);
  if (!ticked.length) throw new Error(none);
  return ticked;
}

/** Runs `then` once the dialog it is in has gone, however it went (Done, Escape, the backdrop, another dialog in its
 *  place). Not on StrictMode's pretend unmount (main.tsx): that one mounts it again at once, before the check. */
function useWhenGone(then: (() => void) | undefined) {
  const shown = useRef(false);
  const latest = useRef(then);
  latest.current = then;
  useEffect(() => {
    shown.current = true;
    return () => {
      shown.current = false;
      window.setTimeout(() => {
        if (!shown.current) latest.current?.();
      }, 0);
    };
  }, []);
}

/** The one-time password of a new account, or of a reset one: shown here once; closing the dialog forgets it.
 *  `whenGone`: what to do once it is closed. */
export function TemporaryPassword({ name, password, whenGone, oneTime = true }:
    { name: string; password: string; whenGone?: () => void; oneTime?: boolean }) {
  const { t, toast, closeModal } = useMonitor();
  useWhenGone(whenGone);
  const copy = () => {
    const clip = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (!clip) return;                                     // no clipboard here (not a secure page): nothing, as before
    clip.writeText(password).then(() => toast(t.copied), () => undefined);
  };
  return (
    <>
      <h3>{oneTime ? t.tempTitle : t.madeTitle}</h3>
      <p className="lead">{fill(oneTime ? t.tempLead : t.madeLead, { name })}</p>
      <div className="secret">
        <span id="temp-pw">{password}</span>
        <button type="button" className="btn small" id="copy-temp" onClick={copy}>
          <Icon name="hash" className="i sm" />{t.copy2}
        </button>
      </div>
      <div className="actions">
        <button type="button" className="btn primary" onClick={closeModal}>{t.done}</button>
      </div>
    </>
  );
}

/** A new web account: its name, user name, e-mail and role; the server makes its one-time password. */
/** A strong password to pre-fill the field: three short groups of unambiguous letters and digits (no l/1/o/0). The
 *  admin may replace it with a simpler one of their own (at least 8 characters). */
export function suggestPassword(): string {
  const pool = "abcdefghjkmnpqrstuvwxyz23456789";
  const rnd = (max: number) =>
    typeof crypto !== "undefined" && crypto.getRandomValues
      ? crypto.getRandomValues(new Uint32Array(1))[0] % max
      : Math.floor(Math.random() * max);
  const group = () => Array.from({ length: 4 }, () => pool[rnd(pool.length)]).join("");
  return [group(), group(), group()].join("-");
}

/** The password of a new account: pre-filled with a strong suggestion, editable, with a button to suggest another. */
function PasswordField() {
  const { t } = useMonitor();
  const [pw, setPw] = useState(suggestPassword);
  return (
    <label className="field-row" htmlFor="na-pass">
      <span>{t.passwordLabel}</span>
      <span className="pw-row">
        <input className="input" id="na-pass" value={pw} onChange={(e) => setPw(e.currentTarget.value)} required
               minLength={8} maxLength={256} autoCapitalize="none" autoComplete="off" spellCheck={false} />
        <button type="button" className="btn small" onClick={() => setPw(suggestPassword())}>{t.suggest}</button>
      </span>
    </label>
  );
}

export function AddAccountDialog({ roles, reload }: { roles: RoleRow[]; reload: () => void }) {
  const { t, lang, server, openModal } = useMonitor();
  return (
    <>
      <h3>{t.newTitle}</h3>
      <p className="lead">{t.newLead}</p>
      <DialogForm go={t.add} onSubmit={async (form) => {
        const departments = chosenDepartments(form, moreTexts[lang].deptNone);
        const password = field(form, "na-pass");
        const res = await server.post<CreatedAnswer>("/api/auth/users", {
          display_name: field(form, "na-name"), username: field(form, "na-user"), password,
          roles: [checkedRole(form) || "viewer"], ...(departments ? { departments } : {}),
        }, lang);
        // in place of this dialog, even if it was closed meanwhile: the password must not get lost
        openModal(<TemporaryPassword name={res.user?.display_name ?? field(form, "na-name")} password={password} oneTime={false} />);
        reload();
      }}>
        <InputRow id="na-name" label={t.fullName} type="text" required maxLength={200} autoComplete="off" />
        <InputRow id="na-user" label={t.userName} type="text" required maxLength={63} autoCapitalize="none" autoComplete="off" />
        <PasswordField />
        <RolePicker roles={roles} current={["viewer"]} />
        <DeptPicker current={null} />
      </DialogForm>
    </>
  );
}

/** The departments an account sees (applies at its next request, like a role). */
export function DepartmentsDialog({ user, reload }: { user: AccountRow; reload: () => void }) {
  const { lang, server, closeModal, t } = useMonitor();
  const more = moreTexts[lang];
  const open = useStillOpen();
  return (
    <>
      <h3>{fill(more.deptTitle, { name: user.display_name })}</h3>
      <DialogForm go={t.save2} onSubmit={async (form) => {
        await server.post(`/api/auth/users/${user.id}`, { departments: chosenDepartments(form, more.deptNone) }, lang);
        if (open.current) closeModal();
        reload();
      }}>
        <DeptPicker current={user.departments} />
      </DialogForm>
    </>
  );
}

/** An account's role (applies at its next request). */
export function RoleDialog({ user, roles, reload }: { user: AccountRow; roles: RoleRow[]; reload: () => void }) {
  const { t, lang, server, closeModal } = useMonitor();
  const open = useStillOpen();
  return (
    <>
      <h3>{fill(t.roleTitle, { name: user.display_name })}</h3>
      <DialogForm go={t.save2} onSubmit={async (form) => {
        await server.post(`/api/auth/users/${user.id}`, { roles: [checkedRole(form) ?? null] }, lang);
        if (open.current) closeModal();
        reload();
      }}>
        <RolePicker roles={roles} current={user.roles || []} />
      </DialogForm>
    </>
  );
}

/** "Reset the password of …?": every session of the account ends, and the new one-time password is shown.
 *  Your own account too, and then this page's session has ended with the others: the list is read again only once
 *  the password's dialog is closed — that read finds the session gone and sends you to sign in with the new password.
 *  (The old page read it at once, and was sent to sign in before the password could be read.) */
export function ResetDialog({ user, reload }: { user: AccountRow; reload: () => void }) {
  const { t, lang, me, server, openModal } = useMonitor();
  const self = me?.id === user.id;
  return (
    <ConfirmDialog title={fill(t.resetTitle, { name: user.display_name })} lead={t.resetLead} go={t.resetGo}
      action={async () => {
        const res = await server.post<ResetAnswer>(`/api/auth/users/${user.id}/password`, {}, lang);
        // in place of this dialog, even if it was closed meanwhile: the password must not get lost
        openModal(<TemporaryPassword name={user.display_name} password={res.temporary_password ?? ""}
                                     whenGone={self ? reload : undefined} />);
        if (!self) reload();
      }} />
  );
}

/** "Disable …?": signed out at once, no sign-in until enabled again; nothing they did is deleted. */
export function DisableDialog({ user, reload }: { user: AccountRow; reload: () => void }) {
  const { t, lang, server, closeModal } = useMonitor();
  const open = useStillOpen();
  return (
    <ConfirmDialog title={fill(t.disableTitle, { name: user.display_name })} lead={t.disableLead} go={t.disableBtn}
      tone="danger" action={async () => {
        await server.post(`/api/auth/users/${user.id}`, { status: "disabled" }, lang);
        if (open.current) closeModal();
        reload();
      }} />
  );
}
