/* The pages speak English and Uzbek (every text in both, as everywhere in the platform): the person's choice, kept
   in this browser, else the language chosen for this server (agentco setup). Each page keeps its texts beside it
   (texts.ts) as { en, uz } with the same keys, so a missing translation does not compile. */
import { recall, remember } from "./storage";

export type Lang = "en" | "uz";

const KEY = "agentco-lang";

export function savedLang(): Lang | null {
  const lang = recall(KEY);
  return lang === "en" || lang === "uz" ? lang : null;
}

export function saveLang(lang: Lang): void {
  remember(KEY, lang);
}

/** A text with its {placeholders} filled in ("Signed in as {name}"). */
export function fill(text: string, vars: Record<string, string | number> = {}): string {
  return text.replace(/\{(\w+)\}/g, (whole, key: string) => (key in vars ? String(vars[key]) : whole));
}
