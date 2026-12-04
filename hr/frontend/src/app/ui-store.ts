// Shell UI preferences (theme + text size), persisted per browser.
import { useEffect, useState } from "react";
import { create } from "zustand";

export type Theme = "light" | "dark";
/** «Katta shrift»: every rem-sized text and space grows by a quarter (html font-size), kept in this browser. */
export type TextSize = "normal" | "large";

const THEME_KEY = "hr.theme";
const TEXT_KEY = "hr.textSize";

function readStored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // storage unavailable (private mode): fall back to defaults
  }
}

function writeStored(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* storage unavailable: preference lives in memory for this tab only */
  }
}

/** Agent 02's dark variables hang off `html[data-theme="dark"]`. */
export function applyTheme(theme: Theme) {
  const root = document.documentElement;
  root.dataset.theme = theme;
  root.style.colorScheme = theme;
}

export function applyTextSize(size: TextSize) {
  document.documentElement.dataset.textSize = size;
}

export function readInitialTextSize(): TextSize {
  return readStored(TEXT_KEY) === "large" ? "large" : "normal";
}

/** The reference is drawn in light mode only, so light is the default regardless of the OS setting. */
export function readInitialTheme(): Theme {
  return readStored(THEME_KEY) === "dark" ? "dark" : "light";
}

interface ShellUiState {
  theme: Theme;
  textSize: TextSize;
  setTheme: (theme: Theme) => void;
  setTextSize: (size: TextSize) => void;
}

export const useShellUi = create<ShellUiState>((set) => ({
  theme: readInitialTheme(),
  textSize: readInitialTextSize(),
  setTheme: (theme) => {
    writeStored(THEME_KEY, theme);
    applyTheme(theme);
    set({ theme });
  },
  setTextSize: (textSize) => {
    writeStored(TEXT_KEY, textSize);
    applyTextSize(textSize);
    set({ textSize });
  },
}));

export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const onChange = () => setMatches(media.matches);
    onChange();
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, [query]);
  return matches;
}

/** Below this width the sidebar becomes an off-canvas panel (CONTRACTS.md §5). */
export const DESKTOP_QUERY = "(min-width: 1024px)";
