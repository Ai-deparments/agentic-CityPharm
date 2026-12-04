// "Light / Dark" segmented pill from the bottom of the sidebar. The choice is persisted and mirrored
// to <html data-theme>; the dark palette itself is supplied by the design system.
import { useId } from "react";
import { motion } from "motion/react";
import { Moon } from "lucide-react";
import { cn } from "@/lib/cn";
import { useT, type MessageKey } from "@/i18n";
import { useShellUi, type Theme } from "../ui-store";
import { SunIcon } from "./icons";
import { focusRing } from "./styles";

function MoonIcon({ size = 16, className }: { size?: number | string; className?: string }) {
  return <Moon size={size} strokeWidth={1.5} fill="currentColor" className={className} aria-hidden="true" />;
}

const OPTIONS: readonly { value: Theme; label: MessageKey; icon: typeof SunIcon }[] = [
  { value: "light", label: "common.theme.light", icon: SunIcon },
  { value: "dark", label: "common.theme.dark", icon: MoonIcon },
];

export function ThemeSwitch({ className }: { className?: string }) {
  const t = useT();
  const theme = useShellUi((state) => state.theme);
  const setTheme = useShellUi((state) => state.setTheme);
  const thumbId = useId();

  return (
    <div
      role="radiogroup"
      aria-label={t("shell.theme.label")}
      className={cn("flex h-12 w-full rounded-full bg-subtle p-1", className)}
    >
      {OPTIONS.map(({ value, label, icon: Icon }) => {
        const selected = theme === value;
        return (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => setTheme(value)}
            className={cn(
              "relative flex h-10 flex-1 items-center justify-center gap-2 rounded-full text-sm font-bold transition-colors duration-150",
              selected ? "text-ink" : "text-ink-2 hover:text-ink",
              focusRing,
            )}
          >
            {selected && (
              <motion.span
                layoutId={thumbId}
                transition={{ type: "spring", stiffness: 420, damping: 34 }}
                className="absolute inset-0 rounded-full bg-surface shadow-[0_6px_16px_-2px_rgba(18,24,40,0.12),0_1px_2px_rgba(18,24,40,0.05)]"
              />
            )}
            <Icon size={16} className="relative" />
            <span className="relative">{t(label)}</span>
          </button>
        );
      })}
    </div>
  );
}
