// Localization core — Uzbek (Latin) is the default; Russian is the second language (a key without Russian text falls
// back to Uzbek). Which languages a company offers, and its default, come from its brand (src/lib/brand.ts). Components call `t("module.area.item")` (typed keys) or `tEnum("module.enum", value)` for enum labels.
// The choice is kept in this browser (LOCALE_KEY) and shared with the sign-in page (src/login). Many labels are read
// once at module load, so switching reloads the page (LangSwitch) rather than re-rendering.
import { create } from "zustand";
import { DEFAULT_LOCALE, SUPPORTED_LOCALES, type Locale, type Messages } from "./types";
import { uz, type UzMessageKey } from "./uz";
import { ru } from "./ru";
import { currencyUnit, currentBrand, timezoneLabel, useBrandStore, type Brand } from "@/lib/brand";

export type { Locale } from "./types";
export type MessageKey = UzMessageKey;
export type MessageParams = Record<string, string | number>;

const dictionaries: Partial<Record<Locale, Messages>> = { uz, ru };

interface LocaleState {
  locale: Locale;
  setLocale: (locale: Locale) => void;
}

/** Where the chosen language is kept (the sign-in page reads and writes the same key). */
export const LOCALE_KEY = "hr.lang";

/** The languages this company offers that have a dictionary here (the switch shows only these). */
export function offeredLocales(brand: Brand = currentBrand()): Locale[] {
  const offered = brand.languages.filter((lang) => SUPPORTED_LOCALES.includes(lang) && dictionaries[lang]);
  return offered.length ? offered : [DEFAULT_LOCALE];
}

function storedLocale(): Locale | null {
  try {
    const stored = localStorage.getItem(LOCALE_KEY) as Locale | null;
    if (stored && SUPPORTED_LOCALES.includes(stored) && dictionaries[stored]) return stored;
  } catch {
    /* storage unavailable */
  }
  return null;
}

/** The person's own choice when the company offers it, else the company's language, else the first it offers. */
export function savedLocale(brand: Brand = currentBrand()): Locale {
  const offered = offeredLocales(brand);
  const stored = storedLocale();
  if (stored && offered.includes(stored)) return stored;
  if (offered.includes(brand.language as Locale)) return brand.language as Locale;
  return offered[0] ?? DEFAULT_LOCALE;
}

/** Current UI locale. Default `uz`; the person's choice is kept in this browser. */
export const useLocaleStore = create<LocaleState>((set) => ({
  locale: savedLocale(),
  setLocale: (locale) => {
    if (!dictionaries[locale]) {
      console.warn(`[i18n] locale "${locale}" has no dictionary; staying on "${DEFAULT_LOCALE}"`);
      return;
    }
    try {
      localStorage.setItem(LOCALE_KEY, locale);
    } catch {
      /* storage unavailable: this tab only */
    }
    document.documentElement.lang = locale;
    set({ locale });
  },
}));

const warned = new Set<string>();

/** Placeholders every message may use, filled from the company's brand: {app} the app's name, {owner} the company's
 *  name (else the app's), {cur} the money unit, {tz} its clock "(GMT+5)", {year} this year. A caller's own params win. */
function brandParam(name: string): string | number | undefined {
  const brand = currentBrand();
  switch (name) {
    case "app":
      return brand.name;
    case "owner":
      return brand.company || brand.name;
    case "cur":
      return currencyUnit(useLocaleStore.getState().locale, brand.currency);
    case "tz":
      return timezoneLabel(brand.timezone);
    case "year":
      return new Date().getFullYear();
    default:
      return undefined;
  }
}

function interpolate(template: string, params?: MessageParams): string {
  if (!template.includes("{")) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) => {
    if (params && name in params) return String(params[name]);
    const value = brandParam(name);
    return value === undefined ? match : String(value);
  });
}

function lookup(key: string): string | undefined {
  const locale = useLocaleStore.getState().locale;
  return dictionaries[locale]?.[key] ?? dictionaries[DEFAULT_LOCALE]?.[key];
}

/** Translate a known key. Unknown keys return the key itself (and warn once in dev) so the UI never shows blanks. */
export function t(key: MessageKey, params?: MessageParams): string {
  const message = lookup(key);
  if (message === undefined) {
    if (import.meta.env.DEV && !warned.has(key)) {
      warned.add(key);
      console.warn(`[i18n] missing message for "${key}"`);
    }
    return key;
  }
  return interpolate(message, params);
}

/**
 * Display label for a backend enum / identifier value: looks up `${prefix}.${value}`.
 * Falls back to the raw value so an unknown enum never breaks rendering.
 */
export function tEnum(prefix: string, value: string | null | undefined, fallback?: string): string {
  if (value === null || value === undefined || value === "") return fallback ?? "—";
  const message = lookup(`${prefix}.${value}`);
  return message ?? fallback ?? value;
}

/** True when the key exists in the active (or default) dictionary. */
export const hasMessage = (key: string): boolean => lookup(key) !== undefined;

/** Hook form of `t` — re-renders the component when the locale changes (future ru / en switch). */
export function useT() {
  useLocaleStore((state) => state.locale);
  useBrandStore((state) => state.brand); // {app}, {owner}, {cur} change when the server's brand arrives
  return t;
}

// When the company's brand arrives: if it changes the language these pages should be in (the person has not picked
// one, or picked one the company does not offer), switch. Many labels are read once at module load, so the page
// reloads — only when the brand is kept in this browser, so the reload starts in the right language (no loop).
useBrandStore.subscribe((state, previous) => {
  if (!state.ready || (previous.ready && state.brand === previous.brand)) return;
  const want = savedLocale(state.brand);
  if (want === useLocaleStore.getState().locale) return;
  document.documentElement.lang = want;
  useLocaleStore.setState({ locale: want });
  if (state.kept) window.location.reload();
});
