/* The red box at the top of this view's dialogs (monitor.js openModal's .modal-error): hidden until a save fails, then
   shown on EVERY failure — also one whose message is empty (an answer without `error` over HTTP/2, where the browser
   has no status text: a gateway's 502 or 504 through Caddy), as the old page unhid it with its alert icon whatever the
   message. The frame's ModalError hides itself when its text is empty, so these dialogs draw the box themselves, with
   the same markup. Null: nothing failed (or a new save started). */
import { Icon } from "../../../components/Icon";

export function DialogError({ error }: { error: string | null }) {
  const failed = error !== null;
  return (
    <div className="banner bad modal-error" hidden={!failed} role={failed ? "alert" : undefined}>
      {failed && (
        <>
          <Icon name="alert" />
          <div>{error}</div>
        </>
      )}
    </div>
  );
}
