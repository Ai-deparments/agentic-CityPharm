// "Tahrirlash" of a closed month: the request (reason required) goes to finance; nothing changes until they approve.
import { useState } from "react";
import { toast } from "sonner";
import { Button, Field, Modal, Textarea } from "@/components/ui";
import { useT } from "@/i18n";
import { useRequestEdit } from "../../api/sheet-api";
import { errorText } from "../../pages/salary-sheet-page";

export function RequestEditDialog({ month, label, onClose }: { month: string; label: string; onClose: () => void }) {
  const t = useT();
  const send = useRequestEdit();
  const [reason, setReason] = useState("");
  return (
    <Modal
      open
      onOpenChange={(o) => !o && onClose()}
      title={`${t("payrollSheet.req.title")} — ${label}`}
      description={t("payrollSheet.req.desc")}
      onSubmit={(e) => {
        e.preventDefault();
        send.mutate(
          { month, reason },
          { onSuccess: () => { toast.success(t("payrollSheet.req.sent")); onClose(); }, onError: (err) => toast.error(errorText(err, t("payrollV2.error.generic"))) },
        );
      }}
      footer={
        <>
          <Button type="button" variant="outline" onClick={onClose}>{t("payrollV2.action.cancel")}</Button>
          <Button type="submit" loading={send.isPending} disabled={reason.trim().length < 5}>{t("payrollSheet.req.send")}</Button>
        </>
      }
    >
      <Field label={t("payrollSheet.req.reason")} required>
        <Textarea rows={3} value={reason} placeholder={t("payrollSheet.req.reasonPh")} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </Modal>
  );
}
