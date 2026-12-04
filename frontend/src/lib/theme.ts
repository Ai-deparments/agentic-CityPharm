/* Light, dark, or the system's (""): the person's choice, kept in this browser, on <html data-theme> (base.css). */
import { useCallback, useEffect, useState } from "react";
import { recall, remember } from "./storage";

export type Theme = "" | "dark" | "light";

const KEY = "agentco-theme";
const NEXT: Record<Theme, Theme> = { "": "dark", dark: "light", light: "" };

export function savedTheme(): Theme {
  const theme = recall(KEY);
  return theme === "dark" || theme === "light" ? theme : "";
}

/** Before the first paint (a page's main.tsx), so a dark page never flashes light. */
export function applyTheme(theme: Theme): void {
  const root = document.documentElement;
  if (theme) root.dataset.theme = theme;
  else delete root.dataset.theme;
}

function systemDark(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-color-scheme: dark)").matches;
}

/** The theme in use, whether it looks dark now, and the step to the next (system → dark → light → system). */
export function useTheme(): { theme: Theme; dark: boolean; cycle: () => void } {
  const [theme, setTheme] = useState<Theme>(savedTheme);
  const [system, setSystem] = useState(systemDark);
  useEffect(() => applyTheme(theme), [theme]);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const changed = () => setSystem(media.matches);
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, []);
  const cycle = useCallback(() => {
    const next = NEXT[theme];
    remember(KEY, next || null);
    setTheme(next);
  }, [theme]);
  return { theme, dark: theme === "dark" || (theme === "" && system), cycle };
}
