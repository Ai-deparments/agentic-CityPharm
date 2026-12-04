/* The Bot users dialogs (monitor.js buGrantDialog, buChangeDialog, and the remove confirmation): give a waiting
   account access, change a member's access, take it away. Each sends its change through the view (`send`: the page's
   language, and the view takes the server's answer), then closes; a refusal shows in the dialog's red box. A dialog
   that was closed before its answer came no longer closes whatever dialog is open by then. */
import { useMemo, useState } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { useMonitor } from "../context";
import { ConfirmDialog, DialogForm, InputRow, upTop, useOpen } from "../Modal";
import { accessBody, buName, firstChoice, type Choice } from "./logic";
import { ApproverPicker, AskPicker, BuCard, FrontsPicker, OwnerAutoPicker, RolesPicker } from "./parts";
import type { BotUsersPage, BuAsk, BuContact, BuMember, BuRow, BuSend } from "./types";

const NOBODY: BuAsk = { everyone: false, unset: false, departments: [], agents: [], unknown: [] };
const EVERYONE: BuAsk = { everyone: true, unset: false, departments: [], agents: [], unknown: [] };

/** The pickers' state, and which department's agents list opens at first (some picked without the department). */
function usePickers(ask: BuAsk, fronts: string[] | null, approve: string[], page: BotUsersPage, auto: string[] = []) {
  const [choice, setChoice] = useState<Choice>(() => firstChoice(ask, fronts, approve, page, auto));
  const opened = useMemo(() => {
    const open = new Set(page.departments
      .filter((d) => !(ask.departments ?? []).includes(d.id) && d.agents.some((a) => (ask.agents ?? []).includes(a.id)))
      .map((d) => d.id));
    return (id: string) => open.has(id);
  }, [ask, page]);
  return { choice, setChoice, opened };
}

export function GrantDialog({ row, page, send }: { row: BuContact; page: BotUsersPage; send: BuSend }) {
  const { t, closeModal } = useMonitor();
  const open = useOpen();
  const [name, setName] = useState(row.tg_name || "");
  const [role, setRole] = useState("");
  const [notify, setNotify] = useState(true);
  const [roles, setRoles] = useState<string[]>([]);
  const { choice, setChoice, opened } = usePickers(NOBODY, null, [], page);
  const submit = async (form: HTMLFormElement) => {
    try {
      const body = { ...accessBody(choice, role, page, t.buNeedAsk, page.roles?.length ? roles : undefined),
        telegram_id: row.telegram_id, name, notify };
      await send("grant", body);
      if (open.current) closeModal();
    } catch (err) {
      upTop(form);
      throw err;
    }
  };
  return (
    <>
      <h3>{t.buGrantTitle}</h3>
      <BuCard row={row} />
      <div className="hint-box">
        <Icon name="shield" className="i sm" />
        <span>{t.buCheck}</span>
      </div>
      <DialogForm go={t.buGrant} onSubmit={submit}>
        <InputRow id="bu-name" label={t.buName} type="text" required maxLength={100} autoComplete="off" value={name}
                  onChange={(e) => setName(e.target.value)} />
        <InputRow id="bu-role" label={t.buRole} type="text" maxLength={100} autoComplete="off" value={role}
                  onChange={(e) => setRole(e.target.value)} />
        <RolesPicker page={page} roles={roles} setRoles={setRoles} />
        <AskPicker page={page} choice={choice} setChoice={setChoice} opened={opened} />
        <FrontsPicker page={page} choice={choice} setChoice={setChoice} />
        <ApproverPicker page={page} choice={choice} setChoice={setChoice} open={false} />
        <label className="bu-check">
          <input type="checkbox" id="bu-notify" checked={notify} onChange={(e) => setNotify(e.target.checked)} />
          <span>{t.buNotify}</span>
        </label>
      </DialogForm>
    </>
  );
}

export function ChangeDialog({ row, page, send }: { row: BuMember; page: BotUsersPage; send: BuSend }) {
  const { t, closeModal } = useMonitor();
  const open = useOpen();
  const [role, setRole] = useState(row.role || "");
  const [roles, setRoles] = useState<string[]>(row.roles ?? []);
  const ask = row.ask.unset && !row.roles?.length ? EVERYONE : row.ask;     // with roles, not set = nothing beyond them
  const { choice, setChoice, opened } = usePickers(ask, row.fronts, row.approver_for, page, row.auto_approve ?? []);
  const submit = async (form: HTMLFormElement) => {
    try {
      const body = { ...accessBody(choice, role, page, t.buNeedAsk, page.roles?.length ? roles : undefined), key: row.key };
      await send("change", body);
      if (open.current) closeModal();
    } catch (err) {
      upTop(form);
      throw err;
    }
  };
  return (
    <>
      <h3>{fill(t.buChangeTitle, { name: row.name })}</h3>
      <BuCard row={row} />
      <DialogForm go={t.save2} onSubmit={submit}>
        <InputRow id="bu-role" label={t.buRole} type="text" maxLength={100} autoComplete="off" value={role}
                  onChange={(e) => setRole(e.target.value)} />
        <RolesPicker page={page} roles={roles} setRoles={setRoles} />
        <AskPicker page={page} choice={choice} setChoice={setChoice} opened={opened} />
        <FrontsPicker page={page} choice={choice} setChoice={setChoice} />
        <ApproverPicker page={page} choice={choice} setChoice={setChoice} open={row.approver_for.length > 0} />
      </DialogForm>
    </>
  );
}

/** The owner's one access setting: which of their own requests run without the Approve button. */
export function OwnerAutoDialog({ row, page, send }: { row: BuMember; page: BotUsersPage; send: BuSend }) {
  const { t, closeModal } = useMonitor();
  const open = useOpen();
  const [auto, setAuto] = useState<string[]>(() => [...(row.auto_approve ?? [])]);
  const submit = async (form: HTMLFormElement) => {
    try {
      const known = new Set(page.departments.flatMap((d) => [d.id, ...d.agents.map((a) => a.id)]));
      await send("auto", { key: row.key, auto_approve: auto.includes("*") ? ["*"] : auto.filter((id) => known.has(id)) });
      if (open.current) closeModal();
    } catch (err) {
      upTop(form);
      throw err;
    }
  };
  return (
    <>
      <h3>{t.buOwnerAutoTitle}</h3>
      <BuCard row={row} />
      <div className="hint-box">
        <Icon name="shield" className="i sm" />
        <span>{t.buOwnerAutoLead}</span>
      </div>
      <DialogForm go={t.save2} onSubmit={submit}>
        <OwnerAutoPicker page={page} auto={auto} setAuto={setAuto} />
      </DialogForm>
    </>
  );
}

export function RemoveDialog({ row, send }: { row: BuMember; send: BuSend }) {
  const { t, closeModal } = useMonitor();
  const open = useOpen();
  return (
    <ConfirmDialog
      title={fill(t.buRemoveTitle, { name: row.name })}
      lead={t.buRemoveLead}
      go={t.buRemove}
      tone="danger"
      action={async () => {
        await send("remove", { key: row.key });
        if (open.current) closeModal();
      }}
    />
  );
}

/** Who the owner is in the bots (people.owner, the dashboard owner's alone): an account that has written to a bot in a
 *  private chat — someone with access or someone waiting — becomes the owner; the current owner keeps access to every
 *  agent unless unticked. The server restarts the company so the owner's notices go to the new chat. */
export function OwnerChangeDialog({ row, page, send }: { row: BuMember; page: BotUsersPage; send: BuSend }) {
  const { t, closeModal } = useMonitor();
  const open = useOpen();
  const candidates: BuRow[] = useMemo(() => [
    ...page.members.filter((m) => !m.owner && m.telegram_id !== null && m.first_seen),
    ...page.waiting,
  ], [page]);
  const nameOf = (r: BuRow) => ("name" in r && r.name ? r.name : r.tg_name);
  const [picked, setPicked] = useState(() => (candidates[0] ? String(candidates[0].telegram_id) : ""));
  const [name, setName] = useState(() => (candidates[0] ? nameOf(candidates[0]) : ""));
  const [keep, setKeep] = useState(true);
  if (!candidates.length) {
    return (
      <>
        <h3>{t.buOwnerChangeTitle}</h3>
        <div className="hint-box" data-bu-owner="none">
          <Icon name="telegram" className="i sm" />
          <span>{t.buOwnerNone}</span>
        </div>
      </>
    );
  }
  const choose = (id: string) => {
    setPicked(id);
    const r = candidates.find((c) => String(c.telegram_id) === id);
    if (r) setName(nameOf(r));
  };
  const submit = async (form: HTMLFormElement) => {
    try {
      await send("owner", { telegram_id: Number(picked), name, keep_previous: keep });
      if (open.current) closeModal();
    } catch (err) {
      upTop(form);
      throw err;
    }
  };
  return (
    <>
      <h3>{t.buOwnerChangeTitle}</h3>
      <BuCard row={row} />
      <div className="hint-box">
        <Icon name="shield" className="i sm" />
        <span>{t.buOwnerChangeLead}</span>
      </div>
      <DialogForm go={t.buOwnerGo} onSubmit={submit}>
        <label className="field-row" htmlFor="bu-owner">
          <span>{t.buOwnerPick}</span>
          <select className="input" id="bu-owner" value={picked} onChange={(e) => choose(e.currentTarget.value)}>
            {candidates.map((c) => (
              <option key={c.telegram_id} value={String(c.telegram_id)}>
                {[buName(c, t), c.username ? `@${c.username}` : "", fill(t.buId, { id: String(c.telegram_id) })]
                  .filter(Boolean).join(" · ")}
              </option>
            ))}
          </select>
        </label>
        <InputRow id="bu-owner-name" label={t.buOwnerName} type="text" required maxLength={100} autoComplete="off"
                  value={name} onChange={(e) => setName(e.target.value)} />
        <label className="bu-check">
          <input type="checkbox" id="bu-owner-keep" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
          <span>{fill(t.buOwnerKeep, { name: row.name })}</span>
        </label>
      </DialogForm>
    </>
  );
}
