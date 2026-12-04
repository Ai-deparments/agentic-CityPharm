/* The Roles view's dialogs: make or change a role (its names, whom its holders may ask, the approvals they decide, the
   features that apply to them) and remove one. Each change goes through the view (`send`: the page's language, the
   server's answer taken as the page); a refusal shows in the dialog's red box. A dialog closed before its answer came no
   longer closes whatever dialog is open by then. */
import { useState } from "react";
import { fill } from "../../../lib/i18n";
import { listsAgents, tickDept, toggle } from "../botusers/logic";
import { useMonitor } from "../context";
import { ConfirmDialog, DialogForm, InputRow, upTop, useOpen } from "../Modal";
import { featureName, firstRoleChoice, heldBy, roleBody, type RoleChoice } from "./logic";
import { rolesTexts } from "./moreTexts";
import type { Role, RoSend, RolesPage } from "./types";

export function RoleDialog({ role, page, send }: { role: Role | null; page: RolesPage; send: RoSend }) {
  const { lang, t, closeModal } = useMonitor();
  const s = rolesTexts[lang];
  const open = useOpen();
  const [names, setNames] = useState({ en: role?.name.en ?? "", uz: role?.name.uz ?? "" });
  const [choice, setChoice] = useState<RoleChoice>(() => firstRoleChoice(role));
  const set = (patch: Partial<RoleChoice>) => setChoice((old) => ({ ...old, ...patch }));
  const others = (role?.features ?? []).filter((f) => !featureName(page, f));    // a feature no package offers now
  const submit = async (form: HTMLFormElement) => {
    try {
      await send("save", roleBody(choice, names, page, role, s.roNeedName, s.roNeedAsk));
      if (open.current) closeModal();
    } catch (err) {
      upTop(form);
      throw err;
    }
  };
  return (
    <>
      <h3>{role ? fill(s.roEditTitle, { name: role.label }) : s.roAddTitle}</h3>
      <DialogForm go={s.roMake} onSubmit={submit}>
        <div className="st-pair">
          <InputRow id="ro-name-uz" label={s.roNameUz} value={names.uz} maxLength={60} autoComplete="off"
                    onChange={(e) => setNames((n) => ({ ...n, uz: e.target.value }))} />
          <InputRow id="ro-name-en" label={s.roNameEn} value={names.en} maxLength={60} autoComplete="off"
                    onChange={(e) => setNames((n) => ({ ...n, en: e.target.value }))} />
        </div>
        <small className="hint">{s.roNameHint}</small>
        <fieldset className="bu-set">
          <legend>{s.roAskTitle}</legend>
          {(["none", "all", "some"] as const).map((mode) => (
            <label className="bu-check" key={mode}>
              <input type="radio" name="ro-ask" value={mode} checked={choice.mode === mode} onChange={() => set({ mode })} />
              <span>{{ none: s.roAskNone, all: s.roAskAll, some: s.roAskSome }[mode]}</span>
            </label>
          ))}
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
                    <details open={!on && d.agents.some((a) => choice.agents.includes(a.id))}>
                      <summary>{t.buOnlySome}</summary>
                      <div className="bu-agents">
                        {d.agents.map((a) => (
                          <label className="bu-check" key={a.id}>
                            <input type="checkbox" data-ask-agent={a.id} disabled={on} checked={on || choice.agents.includes(a.id)}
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
        <fieldset className="bu-set">
          <legend>{s.roApproveTitle}</legend>
          <label className="bu-check">
            <input type="checkbox" data-approve="*" checked={choice.approveAll}
                   onChange={(e) => set({ approveAll: e.currentTarget.checked })} />
            <span>{s.roApproveAll}</span>
          </label>
          <div className="bu-depts">
            {page.departments.map((d) => {
              const on = choice.approveAll || choice.approve.includes(d.id);
              return (
                <div className="bu-dept" key={d.id}>
                  <label className="bu-check">
                    <input type="checkbox" data-approve={d.id} disabled={choice.approveAll} checked={on}
                           onChange={(e) => {
                             const ticked = e.currentTarget.checked;
                             const mine = new Set(d.agents.map((a) => a.id));
                             setChoice((old) => {
                               const rest = old.approve.filter((x) => x !== d.id && !mine.has(x));
                               return { ...old, approve: ticked ? [...rest, d.id] : rest };
                             });
                           }} />
                    <span>{d.name}</span>
                  </label>
                  {listsAgents(d) && (
                    <details open={!on && d.agents.some((a) => choice.approve.includes(a.id))}>
                      <summary>{t.buOnlySome}</summary>
                      <div className="bu-agents">
                        {d.agents.map((a) => (
                          <label className="bu-check" key={a.id}>
                            <input type="checkbox" data-approve={a.id} disabled={on}
                                   checked={on || choice.approve.includes(a.id)}
                                   onChange={(e) => {
                                     const ticked = e.currentTarget.checked;
                                     setChoice((old) => ({ ...old, approve: toggle(old.approve, a.id, ticked) }));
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
        <fieldset className="bu-set">
          <legend>{s.roFeaturesTitle}</legend>
          {!page.features.length && !others.length && <small className="hint">{s.roNoFeatures}</small>}
          {page.features.map((f) => (
            <label className="bu-check" key={f.id}>
              <input type="checkbox" data-feature={f.id} checked={choice.features.includes(f.id)}
                     onChange={(e) => {
                       const ticked = e.currentTarget.checked;
                       setChoice((old) => ({ ...old, features: toggle(old.features, f.id, ticked) }));
                     }} />
              <span>{f.name}</span>
            </label>
          ))}
          {others.map((id) => (
            <label className="bu-check" key={id}>
              <input type="checkbox" data-feature={id} checked={choice.features.includes(id)}
                     onChange={(e) => {
                       const ticked = e.currentTarget.checked;
                       setChoice((old) => ({ ...old, features: toggle(old.features, id, ticked) }));
                     }} />
              <span>{fill(s.roNotInstalled, { x: id })}</span>
            </label>
          ))}
        </fieldset>
      </DialogForm>
    </>
  );
}

export function RemoveRoleDialog({ role, send }: { role: Role; send: RoSend }) {
  const { lang, closeModal } = useMonitor();
  const s = rolesTexts[lang];
  const open = useOpen();
  const n = heldBy(role);
  return (
    <ConfirmDialog title={fill(s.roRemoveTitle, { name: role.label })}
      lead={n === 0 ? s.roRemoveLead0 : fill(s.roRemoveLead, { n: n === null ? "?" : n })} go={s.roRemove} tone="danger"
      action={async () => {
        await send("remove", { id: role.id });
        if (open.current) closeModal();
      }} />
  );
}
