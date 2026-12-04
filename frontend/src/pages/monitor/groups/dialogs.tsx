/* The Groups dialogs: approve a group (or change an approved one) for one department its bot can reach, and who of
   that department answers there; block a group (the bot leaves it); remove a group from the list. Each sends its
   change through the view (`send`: the page's language, and the view takes the server's answer, from
   agentco/apps/pages/services/groups.py through views/groups.py), then closes; a refusal shows in the dialog's red
   box. A dialog that was closed before its answer came no longer closes whatever dialog is open by then. */
import { useState } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { useMonitor } from "../context";
import { ConfirmDialog, DialogForm, upTop, useOpen } from "../Modal";
import { agentLabel, approveBody, choosesAgent, firstPick, groupName, offered, pickDept, type Pick } from "./logic";
import type { GrGroup, GroupsPage, GrSend } from "./types";

export function ApproveDialog({ group, page, send }: { group: GrGroup; page: GroupsPage; send: GrSend }) {
  const { t, closeModal } = useMonitor();
  const open = useOpen();
  const [pick, setPick] = useState<Pick>(() => firstPick(group, page));
  const depts = offered(page, group.front);
  const dept = depts.find((d) => d.id === pick.dept);
  const changing = group.status === "approved";
  const title = groupName(group, t);
  const submit = async (form: HTMLFormElement) => {
    try {
      await send("approve", approveBody(group, pick, page, t.grNeedDept));
      if (open.current) closeModal();
    } catch (err) {
      upTop(form);
      throw err;
    }
  };
  return (
    <>
      <h3>{fill(changing ? t.grChangeTitle : t.grApproveTitle, { title })}</h3>
      <p className="lead">{t.grApproveLead}</p>
      <DialogForm go={changing ? t.save2 : t.grApprove} onSubmit={submit}>
        <fieldset className="bu-set">
          <legend>{t.grDeptTitle}</legend>
          {depts.length ? (
            <div className="bu-agents">
              {depts.map((d) => (
                <label className="bu-check" key={d.id}>
                  <input type="radio" name="gr-dept" value={d.id} data-gr-dept={d.id} checked={pick.dept === d.id}
                         onChange={() => setPick(pickDept(d.id))} />
                  <span>{d.name}</span>
                </label>
              ))}
            </div>
          ) : (
            <div className="hint-box">
              <Icon name="alert" className="i sm" />
              <span>{t.grNoDepts}</span>
            </div>
          )}
        </fieldset>
        {dept && choosesAgent(dept) && (
          <fieldset className="bu-set">
            <legend>{t.grWhoTitle}</legend>
            <label className="bu-check">
              <input type="radio" name="gr-agent" value="" data-gr-agent="" checked={!pick.agent}
                     onChange={() => setPick((old) => ({ ...old, agent: null }))} />
              <span>{t.grHead}</span>
            </label>
            {dept.agents.map((a) => (
              <label className="bu-check" key={a.id}>
                <input type="radio" name="gr-agent" value={a.id} data-gr-agent={a.id} checked={pick.agent === a.id}
                       onChange={() => setPick((old) => ({ ...old, agent: a.id }))} />
                <span>{agentLabel(a)}</span>
              </label>
            ))}
          </fieldset>
        )}
      </DialogForm>
    </>
  );
}

export function BlockDialog({ group, send }: { group: GrGroup; send: GrSend }) {
  const { t, closeModal } = useMonitor();
  const open = useOpen();
  return (
    <ConfirmDialog
      title={fill(t.grBlockTitle, { title: groupName(group, t) })}
      lead={t.grBlockLead}
      go={t.grBlock}
      tone="danger"
      action={async () => {
        await send("block", { chat: group.chat, front: group.front });
        if (open.current) closeModal();
      }}
    />
  );
}

export function RemoveDialog({ group, send }: { group: GrGroup; send: GrSend }) {
  const { t, closeModal } = useMonitor();
  const open = useOpen();
  return (
    <ConfirmDialog
      title={fill(t.grRemoveTitle, { title: groupName(group, t) })}
      lead={t.grRemoveLead}
      go={t.grRemove}
      tone="danger"
      action={async () => {
        await send("remove", { chat: group.chat, front: group.front });
        if (open.current) closeModal();
      }}
    />
  );
}
