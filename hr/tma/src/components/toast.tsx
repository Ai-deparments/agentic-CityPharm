import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { CircleAlert, CircleCheck } from "lucide-react";
import { cn } from "@/lib/cn";
import { tg } from "@/lib/telegram";

type Tone = "success" | "error";
interface ToastState { id: number; text: string; tone: Tone }

const ToastContext = createContext<(text: string, tone?: Tone) => void>(() => undefined);

export const useToast = () => useContext(ToastContext);

/** In-page toast above the bottom bar, 3 s, with a haptic (UX §3.2). */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<ToastState | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const show = useCallback((text: string, tone: Tone = "success") => {
    window.clearTimeout(timer.current);
    setToast({ id: Date.now(), text, tone });
    tg.haptic(tone);
    timer.current = window.setTimeout(() => setToast(null), 3000);
  }, []);

  const value = useMemo(() => show, [show]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-24 z-50 flex justify-center px-4">
        {toast && (
          <div key={toast.id} className={cn("animate-item flex max-w-full items-center gap-2 rounded-full px-4 py-2.5 text-sm font-semibold text-white shadow-lg", toast.tone === "success" ? "bg-[#121828]" : "bg-danger")}>
            {toast.tone === "success" ? <CircleCheck size={18} className="shrink-0 text-[#4fd1a1]" aria-hidden /> : <CircleAlert size={18} className="shrink-0" aria-hidden />}
            <span>{toast.text}</span>
          </div>
        )}
      </div>
    </ToastContext.Provider>
  );
}
