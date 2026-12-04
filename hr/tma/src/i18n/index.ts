import { ru } from "./ru";
import { uz, type MessageKey } from "./uz";

export type { MessageKey };
export type Lang = "uz" | "ru";

const LANG_KEY = "tma.lang";

/** The language: `?lang=ru|uz` (kept for the session), else the Telegram client's language (ru → ru), else Uzbek. */
function pick(): Lang {
  try {
    const asked = new URLSearchParams(window.location.search).get("lang");
    if (asked === "ru" || asked === "uz") {
      sessionStorage.setItem(LANG_KEY, asked);
      return asked;
    }
    const kept = sessionStorage.getItem(LANG_KEY);
    if (kept === "ru" || kept === "uz") return kept;
    const raw = new URLSearchParams(window.location.hash.slice(1)).get("tgWebAppData") ?? "";
    const user = new URLSearchParams(raw).get("user");
    const code = user ? String((JSON.parse(user) as { language_code?: string }).language_code ?? "") : "";
    return code.startsWith("ru") ? "ru" : "uz";
  } catch {
    return "uz";
  }
}

export const lang: Lang = typeof window === "undefined" ? "uz" : pick();
const dict: Record<MessageKey, string> = lang === "ru" ? ru : uz;
if (typeof document !== "undefined") document.documentElement.lang = lang;

/** `{param}` interpolation, same contract as the candidate TMA. A missing key renders the key itself. */
export function t(key: MessageKey, params?: Record<string, string | number>): string {
  const template: string | undefined = dict[key];
  if (template === undefined) return key;
  return params ? template.replace(/\{(\w+)\}/g, (match, name: string) => (name in params ? String(params[name]) : match)) : template;
}

/** A label for an enum value: tEnum("kind", "LATE") → dict["kind.LATE"]; the raw value when there is none. */
export function tEnum(prefix: string, value: string): string {
  const key = `${prefix}.${value}`;
  return key in dict ? dict[key as MessageKey] : value;
}
