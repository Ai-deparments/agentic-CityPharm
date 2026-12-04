import type { ReactNode } from "react";
import { Trash2 } from "lucide-react";
import { useT } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { SuccessIllustration } from "./illustrations";

export interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  /** Default: "O'chirish" for `tone="danger"`, "Tasdiqlash" for `tone="primary"`. */
  confirmLabel?: string;
  /** Default "Bekor qilish". */
  cancelLabel?: string;
  /** danger = red confirm button (deletes). primary = navy (neutral confirmations). */
  tone?: "danger" | "primary";
  /** Spinner on the confirm button while the mutation runs; also blocks closing. */
  loading?: boolean;
  /** Called on confirm. Close the dialog yourself when the mutation settles. */
  onConfirm: () => void;
  /** Extra content between the description and the buttons. */
  children?: ReactNode;
  /** Hide the round icon above the title. */
  hideIcon?: boolean;
}

/** Confirmation modal for destructive actions: Cancel + red confirm, equal widths. */
export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel,
  cancelLabel,
  tone = "danger",
  loading = false,
  onConfirm,
  children,
  hideIcon = false,
}: ConfirmDialogProps) {
  const t = useT();
  return (
    <Modal
      open={open}
      onOpenChange={(next) => !loading && onOpenChange(next)}
      size="sm"
      dismissible={!loading}
      title={
        <span className="flex flex-col gap-5">
          {tone === "danger" && !hideIcon ? (
            <span className="grid size-12 place-items-center rounded-full bg-danger-soft text-danger" aria-hidden>
              <Trash2 className="size-5" />
            </span>
          ) : null}
          <span>{title}</span>
        </span>
      }
      description={description}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={loading}>
            {cancelLabel ?? t("common.confirm.cancel")}
          </Button>
          <Button variant={tone === "danger" ? "danger" : "primary"} onClick={onConfirm} loading={loading}>
            {confirmLabel ?? (tone === "danger" ? t("common.confirm.delete") : t("common.action.confirm"))}
          </Button>
        </>
      }
    >
      {children}
    </Modal>
  );
}

export interface SuccessDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  /** Label of the full-width button. Default "Tayyor". */
  actionLabel?: string;
  /** Default: closes the dialog. */
  onAction?: () => void;
  children?: ReactNode;
}

/** Success modal (frame 69): green ring + check + confetti, 32 px title, one full-width button. */
export function SuccessDialog({ open, onOpenChange, title, description, actionLabel, onAction, children }: SuccessDialogProps) {
  const t = useT();
  return (
    <Modal open={open} onOpenChange={onOpenChange} size="md" align="center" aria-label={typeof title === "string" ? title : t("components.dialog.success")}>
      <SuccessIllustration className="mx-auto mt-2 w-[220px]" />
      <h2 className="mt-6 text-[32px] font-bold leading-10 text-ink">{title}</h2>
      {description ? <p className="mt-4 text-lg font-medium text-ink">{description}</p> : null}
      {children}
      <Button size="lg" fullWidth className="mt-8" onClick={() => (onAction ? onAction() : onOpenChange(false))}>
        {actionLabel ?? t("common.action.done")}
      </Button>
    </Modal>
  );
}
