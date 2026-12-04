/* The pieces the rows and the dialogs share (monitor.js buAccount, buCard, buAskPicker, buFrontsPicker,
   buApproverPicker): a Telegram account's handle and ID, the person's card at the top of a dialog, and the pickers of
   whom they may ask, which bots they use, which approvals they decide and which roles they hold. */
import { fill } from "../../../lib/i18n";
import { PersonAvatar } from "../bits";
import { useMonitor } from "../context";
import { autoScopes, buName, listsAgents, scopeName, seenText, tickApproveDept, tickDept, toggle, type Choice } from "./logic";
import type { BotUsersPage, BuRow } from "./types";

/** "@username ID 123", "no @username ID 123", or "no Telegram account" (a member without an ID). */
export function Account({ row }: { row: BuRow }) {
  const { t } = useMonitor();
  if (row.telegram_id === null || row.telegram_id === undefined) {
    return <span className="bu-handle none">{t.buNoTelegram}</span>;
  }
  return (
    <>
      {row.username
        ? <span className="bu-handle">{`@${row.username}`}</span>
        : <span className="bu-handle none">{t.buNoUsername}</span>}
      <span className="bu-id">{fill(t.buId, { id: String(row.telegram_id) })}</span>
    </>
  );
}

/** Who the dialog is about: avatar, name, account, how they wrote. */
export function BuCard({ row }: { row: BuRow }) {
  const { t, f } = useMonitor();
  const name = buName(row, t);
  const seen = seenText(row, t, f);
  return (
    <div className="bu-card">
      <PersonAvatar person={{ name }} />
      <div>
        <b>{name}</b>
        <div className="bu-account"><Account row={row} /></div>
        {seen ? <small className="bu-meta">{seen}</small> : null}
      </div>
    </div>
  );
}

interface PickerProps {
  page: BotUsersPage;
  choice: Choice;
  setChoice: (update: (old: Choice) => Choice) => void;
}

/** Whom they may ask: everyone, or the departments (all their agents) and agents ticked below. A department's agents
 *  list opens by itself when some of them were picked without the department. */
export function AskPicker({ page, choice, setChoice, opened }: PickerProps & { opened: (deptId: string) => boolean }) {
  const { t } = useMonitor();
  return (
    <fieldset className="bu-set">
      <legend>{t.buAskTitle}</legend>
      <label className="bu-check">
        <input type="radio" name="ask" value="all" checked={choice.mode === "all"}
               onChange={() => setChoice((old) => ({ ...old, mode: "all" }))} />
        <span>{t.buAskAll}</span>
      </label>
      <label className="bu-check">
        <input type="radio" name="ask" value="some" checked={choice.mode === "some"}
               onChange={() => setChoice((old) => ({ ...old, mode: "some" }))} />
        <span>{t.buAskSome}</span>
      </label>
      <div className="bu-depts" hidden={choice.mode !== "some"}>
        {page.departments.map((d) => {
          const on = choice.depts.includes(d.id);
          return (
            <div className="bu-dept" key={d.id}>
              <label className="bu-check">
                <input type="checkbox" data-ask-dept={d.id} checked={on}
                       onChange={(e) => {
                         const ticked = e.currentTarget.checked;
                         setChoice((old) => tickDept(old, page, d.id, ticked));
                       }} />
                <span><b>{d.name}</b>{" "}<small>{fill(t.buStaff, { n: d.agents.length })}</small></span>
              </label>
              {listsAgents(d) && (
                <details open={opened(d.id)}>
                  <summary>{t.buOnlySome}</summary>
                  <div className="bu-agents">
                    {d.agents.map((a) => (
                      <label className="bu-check" key={a.id}>
                        <input type="checkbox" data-ask-agent={a.id} data-dept={d.id} disabled={on}
                               checked={on || choice.agents.includes(a.id)}
                               onChange={(e) => {
                                 const ticked = e.currentTarget.checked;
                                 setChoice((old) => ({ ...old, agents: toggle(old.agents, a.id, ticked) }));
                               }} />
                        <span>{a.name}{a.persona ? <>{" "}<small>{a.persona}</small></> : null}</span>
                      </label>
                    ))}
                  </div>
                </details>
              )}
            </div>
          );
        })}
      </div>
    </fieldset>
  );
}

/** Which bots they may use: only when the company has two or more bots for members. */
export function FrontsPicker({ page, choice, setChoice }: PickerProps) {
  const { t } = useMonitor();
  if (page.fronts.length < 2) return null;
  return (
    <fieldset className="bu-set">
      <legend>{t.buBotsTitle}</legend>
      {page.fronts.map((fr) => (
        <label className="bu-check" key={fr.id}>
          <input type="checkbox" data-front={fr.id} checked={choice.fronts.includes(fr.id)}
                 onChange={(e) => {
                   const ticked = e.currentTarget.checked;
                   setChoice((old) => ({ ...old, fronts: toggle(old.fronts, fr.id, ticked) }));
                 }} />
          <span>{fr.label}</span>
        </label>
      ))}
    </fieldset>
  );
}

/** The roles they hold (made on the Roles page): what each gives adds to what is chosen here. Only when the company
 *  has roles. */
export function RolesPicker({ page, roles, setRoles }: {
  page: BotUsersPage; roles: string[]; setRoles: (update: (old: string[]) => string[]) => void;
}) {
  const { t } = useMonitor();
  if (!page.roles?.length) return null;
  return (
    <fieldset className="bu-set">
      <legend>{t.buRolesTitle}</legend>
      <small className="hint">{t.buRolesHint}</small>
      <div className="bu-agents">
        {page.roles.map((r) => (
          <label className="bu-check" key={r.id}>
            <input type="checkbox" data-role={r.id} checked={roles.includes(r.id)}
                   onChange={(e) => {
                     const ticked = e.currentTarget.checked;
                     setRoles((old) => toggle(old, r.id, ticked));
                   }} />
            <span>{r.name}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** Approvals: the departments whose approvals they decide (folded away unless they already decide some). */
export function ApproverPicker({ page, choice, setChoice, open }: PickerProps & { open: boolean }) {
  const { t } = useMonitor();
  const offered = autoScopes(choice, page);
  return (
    <details className="bu-more" open={open}>
      <summary>{t.buMore}</summary>
      <fieldset className="bu-set">
        <legend>{t.buApproverTitle}</legend>
        <div className="bu-depts">
          {page.departments.map((d) => {
            const on = choice.approve.includes(d.id);
            return (
              <div className="bu-dept" key={d.id}>
                <label className="bu-check">
                  <input type="checkbox" data-approve={d.id} checked={on}
                         onChange={(e) => {
                           const ticked = e.currentTarget.checked;
                           setChoice((old) => tickApproveDept(old, page, d.id, ticked));
                         }} />
                  <span>{d.name}</span>
                </label>
                {listsAgents(d) && (
                  <details open={!on && d.agents.some((a) => choice.approve.includes(a.id))}>
                    <summary>{t.buOnlySome}</summary>
                    <div className="bu-agents">
                      {d.agents.map((a) => (
                        <label className="bu-check" key={a.id}>
                          <input type="checkbox" data-approve={a.id} disabled={on} checked={on || choice.approve.includes(a.id)}
                                 onChange={(e) => {
                                   const ticked = e.currentTarget.checked;
                                   setChoice((old) => ({ ...old, approve: toggle(old.approve, a.id, ticked),
                                     auto: ticked ? old.auto : old.auto.filter((x) => x !== a.id) }));
                                 }} />
                          <span>{a.name}{a.persona ? <>{" "}<small>{a.persona}</small></> : null}</span>
                        </label>
                      ))}
                    </div>
                  </details>
                )}
              </div>
            );
          })}
        </div>
      </fieldset>
      <fieldset className="bu-set" data-auto-set="">
        <legend>{t.buAutoTitle}</legend>
        <p className="muted bu-hint">{t.buAutoHint}</p>
        {offered.length ? (
          <div className="bu-agents">
            {offered.map((id) => (
              <label className="bu-check" key={id}>
                <input type="checkbox" data-auto={id} checked={choice.auto.includes(id)}
                       onChange={(e) => {
                         const ticked = e.currentTarget.checked;
                         setChoice((old) => ({ ...old, auto: toggle(old.auto, id, ticked) }));
                       }} />
                <span>{scopeName(page, id)}</span>
              </label>
            ))}
          </div>
        ) : <p className="muted bu-hint" data-auto-none="">{t.buAutoNone}</p>}
      </fieldset>
    </details>
  );
}

/** The owner's own requests that run without the button: everything, or departments and agents ticked below. */
export function OwnerAutoPicker({ page, auto, setAuto }: {
  page: BotUsersPage; auto: string[]; setAuto: (update: (old: string[]) => string[]) => void;
}) {
  const { t } = useMonitor();
  const all = auto.includes("*");
  return (
    <fieldset className="bu-set">
      <legend>{t.buAutoTitle}</legend>
      <label className="bu-check">
        <input type="checkbox" data-auto="*" checked={all}
               onChange={(e) => {
                 const ticked = e.currentTarget.checked;
                 setAuto(() => (ticked ? ["*"] : []));
               }} />
        <span>{t.buAutoAll}</span>
      </label>
      <div className="bu-depts" hidden={all}>
        {page.departments.map((d) => {
          const on = auto.includes(d.id);
          return (
            <div className="bu-dept" key={d.id}>
              <label className="bu-check">
                <input type="checkbox" data-auto={d.id} checked={on}
                       onChange={(e) => {
                         const ticked = e.currentTarget.checked;
                         const mine = new Set(d.agents.map((a) => a.id));
                         setAuto((old) => {
                           const rest = old.filter((x) => x !== d.id && !mine.has(x));
                           return ticked ? [...rest, d.id] : rest;
                         });
                       }} />
                <span><b>{d.name}</b>{" "}<small>{fill(t.buStaff, { n: d.agents.length })}</small></span>
              </label>
              {listsAgents(d) && (
                <details open={!on && d.agents.some((a) => auto.includes(a.id))}>
                  <summary>{t.buOnlySome}</summary>
                  <div className="bu-agents">
                    {d.agents.map((a) => (
                      <label className="bu-check" key={a.id}>
                        <input type="checkbox" data-auto={a.id} disabled={on} checked={on || auto.includes(a.id)}
                               onChange={(e) => {
                                 const ticked = e.currentTarget.checked;
                                 setAuto((old) => toggle(old, a.id, ticked));
                               }} />
                        <span>{a.name}{a.persona ? <>{" "}<small>{a.persona}</small></> : null}</span>
                      </label>
                    ))}
                  </div>
                </details>
              )}
            </div>
          );
        })}
      </div>
    </fieldset>
  );
}
