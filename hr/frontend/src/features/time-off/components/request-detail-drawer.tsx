// "Detail Time Off" drawer (frame 33). `mode="own"` = Cancel Request / Edit; `mode="manager"` = Reject / Approve (no reference — professional decision).
import { useState, type ReactNode } from "react";
import { toast } from "sonner";
import { employeeById, employeeOr } from "@/lib/directory";
import { Avatar, Button, Drawer } from "@/components/ui";
import { ConfirmDialog, FileField, fromOdooLive, PersonCell, SourceBadge } from "@/components/shared";
import { useT, type MessageKey } from "@/i18n";
import { formatDate } from "@/lib/format";
import { useSetRequestStatus, useUpdateRequest } from "../api/queries";
import type { LeaveType, RequestStatus, TimeOffRequest } from "../data/types";
import { daysLabel } from "../lib/dates";
import { RequestStatusBadge } from "./request-cells";

function Item({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <div className={className}>
      <p className="text-sm font-medium text-ink-3">{label}</p>
      <div className="mt-2 text-sm font-semibold text-ink">{children}</div>
    </div>
  );
}

interface RequestDetailDrawerProps {
  request: TimeOffRequest | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mode: "own" | "manager";
  types: ReadonlyMap<string, LeaveType>;
  onEdit?: (request: TimeOffRequest) => void;
}

type PendingAction = "cancel" | "approve" | "reject" | null;

/** Dictionary keys per confirm action; resolved with `t` at render time. */
const ACTION_COPY: Record<Exclude<PendingAction, null>, { title: MessageKey; description: MessageKey; confirm: MessageKey; status: RequestStatus; done: MessageKey }> = {
  cancel: {
    title: "time-off.detail.cancelTitle",
    description: "time-off.detail.cancelDescription",
    confirm: "time-off.detail.cancelRequest",
    status: "CANCELLED",
    done: "time-off.toast.requestCancelled",
  },
  approve: {
    title: "time-off.detail.approveTitle",
    description: "time-off.detail.approveDescription",
    confirm: "common.action.approve",
    status: "APPROVED",
    done: "time-off.toast.requestApproved",
  },
  reject: {
    title: "time-off.detail.rejectTitle",
    description: "time-off.detail.rejectDescription",
    confirm: "common.action.reject",
    status: "REJECTED",
    done: "time-off.toast.requestRejected",
  },
};

export function RequestDetailDrawer({ request, open, onOpenChange, mode, types, onEdit }: RequestDetailDrawerProps) {
  const t = useT();
  const [action, setAction] = useState<PendingAction>(null);
  const setStatus = useSetRequestStatus();
  const update = useUpdateRequest();

  const employee = request ? employeeOr(request.employeeId, request.employeeName) : undefined;
  const assignee = request?.assigneeId ? employeeById(request.assigneeId) : undefined;
  const type = request ? types.get(request.typeId) : undefined;
  const isPending = request?.status === "PENDING";

  const runAction = () => {
    if (!request || !action) return;
    const copy = ACTION_COPY[action];
    setStatus.mutate(
      { id: request.id, status: copy.status },
      {
        onSuccess: () => {
          toast.success(t(copy.done));
          setAction(null);
          onOpenChange(false);
        },
        onError: () => toast.error(t("time-off.toast.actionFailed")),
      },
    );
  };

  const uploadAttachment = (file: File | null) => {
    if (!request || !file) return;
    update.mutate(
      { id: request.id, input: { attachmentName: file.name } },
      { onSuccess: () => toast.success(t("time-off.toast.attached", { name: file.name })), onError: () => toast.error(t("time-off.toast.uploadFailed")) },
    );
  };

  const fromOdoo = fromOdooLive(request);
  const footer = fromOdoo ? (
    <>
      <span className="mr-auto text-sm text-ink-3">{t("time-off.detail.decidedInOdoo")}</span>
      <Button variant="secondary" onClick={() => onOpenChange(false)}>
        {t("common.action.close")}
      </Button>
    </>
  ) :
    mode === "own" ? (
      <>
        <Button variant="secondary" disabled={!request || request.status === "CANCELLED" || request.status === "REJECTED"} onClick={() => setAction("cancel")}>
          {t("time-off.detail.cancelRequest")}
        </Button>
        <Button disabled={!request} onClick={() => request && onEdit?.(request)}>
          {t("common.action.edit")}
        </Button>
      </>
    ) : isPending ? (
      <>
        <Button variant="secondary" onClick={() => setAction("reject")}>
          {t("common.action.reject")}
        </Button>
        <Button onClick={() => setAction("approve")}>{t("common.action.approve")}</Button>
      </>
    ) : (
      <Button variant="secondary" onClick={() => onOpenChange(false)}>
        {t("common.action.close")}
      </Button>
    );

  const copy = action ? ACTION_COPY[action] : null;

  return (
    <>
      <Drawer open={open} onOpenChange={onOpenChange} title={t("time-off.detail.title")} headerExtra={request ? <span className="flex items-center gap-2"><RequestStatusBadge status={request.status} /><SourceBadge mark={request} /></span> : null} footer={footer}>
        {request ? (
          <div className="flex flex-col gap-7">
            {mode === "manager" && employee ? (
              <Item label={t("common.label.employee")}>
                <PersonCell name={employee.name} secondary={employee.email} avatar={<Avatar name={employee.name} tint={employee.avatarTint} size="sm" />} />
              </Item>
            ) : null}
            <div className="grid grid-cols-2 gap-6">
              <Item label={t("common.label.from")}>{formatDate(request.from)}</Item>
              <Item label={t("common.label.to")}>{formatDate(request.to)}</Item>
            </div>
            <Item label={t("common.label.total")}>{daysLabel(request.totalDays)}</Item>
            <Item label={t("common.label.type")}>{type?.name ?? "-"}</Item>
            {request.note ? <Item label={t("common.label.note")}>{request.note}</Item> : null}
            {assignee ? <Item label={t("time-off.label.assignee")}>{assignee.name}</Item> : null}
            <div>
              <Item label={t("time-off.label.attachment")}>{request.attachmentName ?? "-"}</Item>
              {mode === "own" ? (
                <div className="mt-4">
                  <FileField accept=".pdf,.docx,.png,.jpeg,.jpg" maxSizeMb={5} placeholder={t("time-off.form.uploadAttachment")} onChange={uploadAttachment} disabled={update.isPending} />
                  <p className="mt-2 text-xs font-medium text-ink-3">{t("time-off.form.attachmentHint")}</p>
                </div>
              ) : null}
            </div>
          </div>
        ) : null}
      </Drawer>

      <ConfirmDialog
        open={action !== null}
        onOpenChange={(next) => !next && setAction(null)}
        title={copy ? t(copy.title) : ""}
        description={copy ? t(copy.description) : undefined}
        confirmLabel={copy ? t(copy.confirm) : undefined}
        cancelLabel={action === "cancel" ? t("common.action.back") : t("common.action.cancel")}
        tone={action === "approve" ? "primary" : "danger"}
        loading={setStatus.isPending}
        onConfirm={runAction}
      />
    </>
  );
}
