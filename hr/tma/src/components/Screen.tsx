import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { ChevronLeft } from "lucide-react";
import { useEnv } from "@/lib/env";
import { tg } from "@/lib/telegram";
import { t } from "@/i18n";
import { MainAction, type MainActionProps } from "./MainAction";
import { CompanyMark } from "./ui";

/** Where a screen's content puts its main action (Keldim / Ketdim): right above the tab bar, outside the scroll. */
const FooterSlot = createContext<HTMLElement | null>(null);
export const useFooterSlot = () => useContext(FooterSlot);

interface ScreenProps {
  title?: string;
  /** Right side of the header: company chip or step counter. */
  aside?: ReactNode;
  /** Stack depth > 1: shows Telegram's BackButton (and a chevron in a plain browser). */
  back?: boolean | (() => void);
  /** The bottom tab bar of the current role (TabBar). */
  tabs?: ReactNode;
  action?: MainActionProps;
  children: ReactNode;
}

export function Screen({ title, aside, back = false, tabs, action, children }: ScreenProps) {
  const navigate = useNavigate();
  const env = useEnv();
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const goBack = typeof back === "function" ? back : () => navigate(-1);

  useEffect(() => {
    if (!back) return;
    return tg.showBack(goBack);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- re-bind when the handler identity changes with the route
  }, [Boolean(back), typeof back === "function" ? back : null]);

  return (
    <div className="mx-auto flex h-dvh w-full max-w-[520px] flex-col bg-app">
      {!env.inTelegram && <p className="bg-[#121828] px-4 py-1 text-center text-[11px] font-semibold text-white/80">{t("common.demo")}</p>}
      {title !== undefined && (
        <header className="flex h-14 shrink-0 items-center gap-2 px-4">
          {back && !env.inTelegram && (
            <button type="button" onClick={goBack} aria-label={t("common.back")} className="press -ml-2 grid size-10 place-items-center rounded-full text-ink"><ChevronLeft size={24} aria-hidden /></button>
          )}
          <h1 className="min-w-0 flex-1 truncate text-xl font-semibold">{title}</h1>
          {aside}
        </header>
      )}
      <main className="animate-enter min-h-0 flex-1 overflow-y-auto px-4 pb-6"><FooterSlot.Provider value={slot}>{children}</FooterSlot.Provider></main>
      <div ref={setSlot} />
      {action && <MainAction {...action} />}
      {tabs}
    </div>
  );
}

export function CompanyChip({ name }: { name: string }) {
  return (
    <span className="flex max-w-[45%] shrink-0 items-center gap-1.5 rounded-full bg-surface py-1 pl-1 pr-3 text-[13px] font-semibold shadow-card">
      <CompanyMark size={24} />
      <span className="truncate">{name}</span>
    </span>
  );
}
