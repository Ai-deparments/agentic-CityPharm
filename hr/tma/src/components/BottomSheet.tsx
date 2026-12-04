import { useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { t } from "@/i18n";

/** Modal sheet sliding from the bottom (UX §2.3: 280 ms, backdrop fade). Traps initial focus and closes on Escape / backdrop.
 *  Rendered into <body>: the screen's <main> keeps its enter animation's transform, which would make it the box of a
 *  `fixed` child — the sheet then sat inside the scrolled list, under the header (seen 03.12). */
export function BottomSheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    panel.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      previous?.focus?.();
    };
  }, [onClose]);

  return createPortal(
    <div className="fixed inset-0 z-40 flex items-end justify-center">
      <button type="button" aria-label={t("common.close")} onClick={onClose} className="animate-fade absolute inset-0 bg-overlay" />
      <div ref={panel} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} className="animate-sheet safe-bottom relative max-h-[85dvh] w-full max-w-[520px] overflow-y-auto rounded-t-[20px] bg-surface px-4 pt-3 shadow-sheet outline-none">
        <div aria-hidden className="mx-auto mb-3 h-1 w-10 rounded-full bg-line" />
        <div className="mb-3 flex items-center gap-2">
          <h2 className="flex-1 text-lg font-semibold">{title}</h2>
          <button type="button" onClick={onClose} aria-label={t("common.close")} className="press -mr-2 grid size-10 place-items-center rounded-full text-ink-2"><X size={20} aria-hidden /></button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

export function RadioList<T extends string>({ options, value, onChange }: { options: { value: T; label: string }[]; value: T; onChange: (value: T) => void }) {
  return (
    <div role="radiogroup" className="flex flex-col pb-2">
      {options.map((option) => (
        <button key={option.value} type="button" role="radio" aria-checked={option.value === value} onClick={() => onChange(option.value)} className="press flex min-h-12 items-center gap-3 border-b border-line text-left text-[15px] last:border-b-0">
          <span aria-hidden className={`grid size-5 shrink-0 place-items-center rounded-full border-2 ${option.value === value ? "border-brand" : "border-line"}`}>{option.value === value && <span className="size-2.5 rounded-full bg-brand" />}</span>
          <span className="flex-1">{option.label}</span>
        </button>
      ))}
    </div>
  );
}
