/* Dialogs, as the old page made them (monitor.js openModal, confirmModal, actionsHtml): one at a time over the page;
   it closes with Cancel, Escape (MonitorPage) or a click on the dimmed backdrop — a click that also STARTED there,
   so selecting text in a field and letting go outside no longer closes it. The first field (or the main button) has
   the focus; when it closes, the focus goes back where it was. A form's failure shows in the box above it. */
import { useEffect, useRef, useState, type FormEvent, type InputHTMLAttributes, type ReactNode } from "react";
import { Icon } from "../../components/Icon";
import { errorText } from "./bits";
import { useMonitor } from "./context";

/** `sheet`: the dialog rises from the bottom edge, full width up to a column (Connections → Add a bot). */
export function ModalFrame({ wide, sheet, onClose, children }: {
  wide?: boolean;
  sheet?: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const downOnBack = useRef(false);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const first = Array.from(box.current?.querySelectorAll<HTMLElement>("input:not([type=radio]), .btn.primary") ?? [])
      .find((el) => !el.hidden && (el as HTMLInputElement).type !== "hidden");
    first?.focus();
    return () => {
      if (before && document.contains(before)) before.focus();
    };
  }, []);
  return (
    <div
      className={sheet ? "modal-back sheet" : "modal-back"}
      onPointerDown={(e) => { downOnBack.current = e.target === e.currentTarget; }}
      onClick={(e) => {
        if (e.target === e.currentTarget && downOnBack.current) onClose();
        downOnBack.current = false;
      }}
    >
      <div className={["modal", wide && "wide", sheet && "sheet"].filter(Boolean).join(" ")} role="dialog"
           aria-modal="true" ref={box}>
        {children}
      </div>
    </div>
  );
}

/** The error box and the form with Cancel and the main button. `onSubmit` throws to show its failure; it closes the
 *  dialog itself when it is done. While it runs, the main button waits. */
export function DialogForm({ go, tone = "primary", onSubmit, children, className }: {
  go: string;
  tone?: "primary" | "danger";
  onSubmit: (form: HTMLFormElement) => Promise<void> | void;
  children?: ReactNode;
  className?: string;
}) {
  const { t, closeModal } = useMonitor();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  useEffect(() => {                                        // (set again on every mount: StrictMode mounts twice)
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSubmit(e.currentTarget);
    } catch (err) {
      if (alive.current) setError(errorText(err));
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  return (
    <>
      <ModalError text={error} />
      <form onSubmit={submit} className={className}>
        {children}
        <div className="actions">
          <button type="button" className="btn" onClick={closeModal}>{t.cancel}</button>
          <button type="submit" className={`btn ${tone}`} disabled={busy}>{go}</button>
        </div>
      </form>
    </>
  );
}

/** Whether this dialog is still the one shown (it unmounts when it closes): a dialog closed before its answer came no
 *  longer closes whatever dialog is open by then. */
export function useOpen() {
  const open = useRef(true);
  useEffect(() => {                                        // (set again on every mount: StrictMode mounts twice)
    open.current = true;
    return () => {
      open.current = false;
    };
  }, []);
  return open;
}

/** When a refusal comes back, the top of the dialog (where its red box is) comes into view. */
export function upTop(form: HTMLFormElement) {
  const modal = form.closest(".modal") as HTMLElement | null;
  if (modal && modal.scrollTop > 0) modal.scrollTop = 0;
}

/** The red box at the top of a dialog: hidden while nothing failed; a failure without words still shows it. */
export function ModalError({ text }: { text: string | null }) {
  const failed = text !== null;
  return (
    <div className="banner bad modal-error" hidden={!failed} role={failed ? "alert" : undefined}>
      {failed && (
        <>
          <Icon name="alert" />
          <div>{text}</div>
        </>
      )}
    </div>
  );
}

/** "Are you sure?": a title, a sentence, and the action's button (red for danger). */
export function ConfirmDialog({ title, lead, go, tone = "primary", action }: {
  title: string;
  lead: ReactNode;
  go: string;
  tone?: "primary" | "danger";
  action: () => Promise<void> | void;
}) {
  return (
    <>
      <h3>{title}</h3>
      <p className="lead">{lead}</p>
      <DialogForm go={go} tone={tone} onSubmit={action} />
    </>
  );
}

/** A labelled field of a dialog (monitor.js inputRow). */
export function InputRow({ id, label, ...input }: { id: string; label: string } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="field-row" htmlFor={id}>
      <span>{label}</span>
      <input className="input" id={id} spellCheck={false} {...input} />
    </label>
  );
}
