import { useEffect, useRef } from "react";
import { cn } from "@/lib/cn";
import { tg } from "@/lib/telegram";
import { Button } from "./ui";

export interface MainActionProps {
  label: string;
  onPress: () => void;
  enabled?: boolean;
  pending?: boolean;
  danger?: boolean;
}

/** Binds Telegram's native MainButton and renders a DOM twin (UX §3.6).
 *  Inside Telegram the twin is visually hidden but focusable; in a plain browser it is the visible sticky button. */
export function MainAction({ label, onPress, enabled = true, pending = false, danger = false }: MainActionProps) {
  const native = tg.hasNativeMainButton();
  const handler = useRef(onPress);
  handler.current = onPress;

  useEffect(() => {
    if (!native) return;
    tg.setMainButton({ text: label, visible: true, enabled: enabled && !pending, loading: pending, danger, dark: tg.isDark() });
  }, [native, label, enabled, pending, danger]);

  useEffect(() => {
    if (!native) return;
    const off = tg.onMainButton(() => handler.current());
    return () => {
      off();
      tg.setMainButton({ text: label, visible: false, enabled: false, loading: false, dark: tg.isDark() });
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- bind once per mount; label changes are handled above
  }, [native]);

  const press = () => {
    tg.haptic("light");
    onPress();
  };

  return (
    <div className={cn(native ? "sr-only" : "safe-bottom border-t border-line bg-surface px-4 pt-3")}>
      <Button onClick={press} disabled={!enabled} pending={pending} className={cn("h-14 text-[17px]", danger && "bg-danger text-white")}>{label}</Button>
    </div>
  );
}
