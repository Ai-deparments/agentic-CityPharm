/* A picture of the conversation, large (the owner, 2026-11-21): × closes it (Escape and a press beside it too, as
   every dialog), ← and → (the buttons and the arrow keys) go through every picture of the conversation, in order. */
import { useCallback, useEffect, useState } from "react";
import { fill } from "../../../lib/i18n";
import { Icon } from "../../../components/Icon";
import { useMonitor } from "../context";
import type { SellerTexts } from "./texts";

export function Lightbox({ srcs, start, s }: { srcs: readonly string[]; start: number; s: SellerTexts }) {
  const { closeModal } = useMonitor();
  const n = srcs.length;
  const [at, setAt] = useState(Math.min(Math.max(0, start), Math.max(0, n - 1)));
  const go = useCallback((step: number) => setAt((i) => Math.min(n - 1, Math.max(0, i + step))), [n]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "ArrowLeft") { e.preventDefault(); go(-1); }
      if (e.key === "ArrowRight") { e.preventDefault(); go(1); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [go]);
  if (!n) return null;
  return (
    <div className="sd-lb" id="sd-lightbox">
      <button type="button" className="sd-lb-btn sd-lb-x" id="sd-lb-close" aria-label={s.lbClose} title={s.lbClose}
              onClick={closeModal}><Icon name="close" /></button>
      <img className="sd-lightbox" src={srcs[at]} alt={s.photoAlt} />
      {n > 1 && (
        <>
          <button type="button" className="sd-lb-btn sd-lb-nav prev" id="sd-lb-prev" aria-label={s.lbPrev} title={s.lbPrev}
                  disabled={at === 0} onClick={() => go(-1)}><Icon name="left" /></button>
          <button type="button" className="sd-lb-btn sd-lb-nav next" id="sd-lb-next" aria-label={s.lbNext} title={s.lbNext}
                  disabled={at === n - 1} onClick={() => go(1)}><Icon name="right" /></button>
          <div className="sd-lb-count" id="sd-lb-count">{fill(s.lbCount, { n: at + 1, all: n })}</div>
        </>
      )}
    </div>
  );
}
