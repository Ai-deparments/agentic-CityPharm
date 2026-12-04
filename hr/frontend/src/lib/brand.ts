// The company this HR app is installed for: its name, letters, colour, logo, languages, timezone and currency.
// Nothing about a company is written in the pages' code — it all comes from GET /api/auth/state (public, no sign-in;
// the server reads company.yaml `brand:` / `company:`), asked ONCE here and shared by the HR pages and the sign-in
// page. Until the server answers the pages are a neutral «HR» in a neutral blue; the last answer is kept in this
// browser (same origin = same company) so a reload paints the right name and colour at once.
import { create } from "zustand";

export type BrandLanguage = "uz" | "ru" | "en";

export interface Brand {
  /** The app's name on the pages and in the browser tab, e.g. "Stend HR". */
  name: string;
  /** 1–3 letters in the logo square when there is no logo picture. */
  short: string;
  /** The one brand colour, #rrggbb. */
  color: string;
  /** Languages the pages offer (the switch shows only these; hidden when there is one). */
  languages: BrandLanguage[];
  /** True when the company has a logo picture, served at /brand/logo. */
  logo: boolean;
  /** True when the company has a photo for the sign-in page, served at /brand/photo. */
  photo: boolean;
  /** The company's own (legal) name; "" when not set. */
  company: string;
  /** The pages' language before a person picks one. */
  language: BrandLanguage;
  /** The company's clock, an IANA zone ("Asia/Tashkent"). */
  timezone: string;
  /** ISO 4217 code of the company's money ("UZS", "USD"…). */
  currency: string;
  /** Where people write for help; optional — without it the pages show no address. */
  supportEmail?: string;
}

const LANGS: readonly BrandLanguage[] = ["uz", "ru", "en"];
const CACHE_KEY = "hr.brand";
export const LOGO_URL = "/brand/logo";
export const PHOTO_URL = "/brand/photo";

function browserZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

/** What the pages show before the server has answered: no company's name, a neutral blue. */
export const NEUTRAL_BRAND: Brand = Object.freeze({
  name: "HR",
  short: "HR",
  color: "#2d4bd8",
  languages: ["uz", "ru"],
  logo: false,
  photo: false,
  company: "",
  language: "uz",
  timezone: browserZone(),
  currency: "UZS",
}) as Brand;

const text = (value: unknown, max = 80) => (typeof value === "string" ? value.trim().slice(0, max) : "");

/** The server's `brand` object, checked field by field (anything odd falls back to the neutral value). */
export function parseBrand(raw: unknown): Brand {
  const b = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const languages = Array.isArray(b.languages)
    ? (b.languages.filter((x) => LANGS.includes(x as BrandLanguage)) as BrandLanguage[])
    : [];
  const color = text(b.color, 7);
  const language = text(b.language, 2) as BrandLanguage;
  const currency = text(b.currency, 3).toUpperCase();
  const timezone = text(b.timezone, 64);
  const email = text(b.support_email ?? b.supportEmail, 254);
  let zoneOk = false;
  try {
    zoneOk = Boolean(timezone) && Boolean(new Intl.DateTimeFormat("en", { timeZone: timezone }));
  } catch {
    zoneOk = false;
  }
  const langs = languages.length ? Array.from(new Set(languages)) : NEUTRAL_BRAND.languages;
  return {
    name: text(b.name) || NEUTRAL_BRAND.name,
    short: text(b.short, 3) || NEUTRAL_BRAND.short,
    color: /^#[0-9a-f]{6}$/i.test(color) ? color.toLowerCase() : NEUTRAL_BRAND.color,
    languages: langs,
    logo: b.logo === true,
    photo: b.photo === true,
    company: text(b.company, 120),
    language: LANGS.includes(language) ? language : (langs[0] ?? NEUTRAL_BRAND.language),
    timezone: zoneOk ? timezone : NEUTRAL_BRAND.timezone,
    currency: /^[A-Z]{3}$/.test(currency) ? currency : NEUTRAL_BRAND.currency,
    ...(/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) ? { supportEmail: email } : {}),
  };
}

function readCache(): Brand | null {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    return raw ? parseBrand(JSON.parse(raw)) : null;
  } catch {
    return null;
  }
}

/** Keeps the answer for the next page load; true when it was kept (storage may be off). */
function writeCache(brand: Brand): boolean {
  try {
    const raw = JSON.stringify({ ...brand, support_email: brand.supportEmail });
    localStorage.setItem(CACHE_KEY, raw);
    return localStorage.getItem(CACHE_KEY) === raw;
  } catch {
    return false;
  }
}

interface BrandState {
  brand: Brand;
  /** True once the server has answered (or could not be asked: then the neutral/kept brand stays). */
  ready: boolean;
  /** True when this answer is kept in the browser, so a reload starts with it. */
  kept: boolean;
}

const cached = readCache();

export const useBrandStore = create<BrandState>(() => ({ brand: cached ?? NEUTRAL_BRAND, ready: false, kept: false }));

/** The brand now, outside React. */
export const currentBrand = (): Brand => useBrandStore.getState().brand;

/** The brand in a component; re-renders when the server's answer arrives. */
export const useBrand = (): Brand => useBrandStore((state) => state.brand);

// ------------------------------------------------------------------------------------------- the page around the app
/** White or near-black text on the brand colour, whichever reads better (WCAG relative luminance). */
export function onColor(hex: string): string {
  const channel = (i: number) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  const lum = 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
  return lum > 0.45 ? "#0a0e1a" : "#ffffff";
}

let titlePart = "";
let neutralIcon: string | null = null;

/** The browser tab: "<part> — <brand name>", or the name alone. Pages call it instead of writing document.title. */
export function setPageTitle(part = ""): void {
  titlePart = part;
  const name = currentBrand().name;
  document.title = part ? `${part} — ${name}` : name;
}

function setFavicon(brand: Brand): void {
  let link = document.querySelector<HTMLLinkElement>('link[rel~="icon"]');
  if (!link) {
    link = document.createElement("link");
    link.rel = "icon";
    document.head.appendChild(link);
  }
  if (neutralIcon === null) neutralIcon = link.getAttribute("href") ?? "";
  if (brand.logo) {
    link.removeAttribute("type");
    link.href = LOGO_URL;
  } else if (neutralIcon) {
    link.type = "image/svg+xml";
    link.href = neutralIcon;
  }
}

/** Puts the brand on the page: the colour variables (palette.css mixes every shade from --brand-color), the tab's
 *  title and icon. */
export function applyBrand(brand: Brand = currentBrand()): void {
  const root = document.documentElement;
  root.style.setProperty("--brand-color", brand.color);
  root.style.setProperty("--brand-on", onColor(brand.color));
  setPageTitle(titlePart);
  setFavicon(brand);
}

/** Static copy written with an {app} placeholder (help pages): the app's name put in. */
export const withAppName = (copy: string, brand: Brand = currentBrand()): string => copy.replaceAll("{app}", brand.name);

// ------------------------------------------------------------------------------------------- money and clock labels
/** The money unit after an amount: "soʻm" / "сум" for UZS, else the ISO code ("USD"). */
export function currencyUnit(locale: string, currency: string = currentBrand().currency): string {
  if (currency === "UZS") return locale === "ru" ? "сум" : locale === "en" ? "UZS" : "soʻm";
  return currency;
}

/** "(GMT+5)" for the company's timezone (the times on the attendance pages are on its clock). */
const zoneLabels = new Map<string, string>();
export function timezoneLabel(zone: string = currentBrand().timezone): string {
  const known = zoneLabels.get(zone);
  if (known !== undefined) return known;
  const label = zoneLabel(zone);
  zoneLabels.set(zone, label);
  return label;
}

function zoneLabel(zone: string): string {
  try {
    const part = new Intl.DateTimeFormat("en-US", { timeZone: zone, timeZoneName: "shortOffset" })
      .formatToParts(new Date())
      .find((p) => p.type === "timeZoneName")?.value;
    return part ? `(${part})` : "";
  } catch {
    return "";
  }
}

// ------------------------------------------------------------------------------------------- asking the server
let pending: Promise<Brand> | null = null;

/** Asks GET /api/auth/state once; every caller shares the answer. */
export function loadBrand(): Promise<Brand> {
  if (pending) return pending;
  pending = fetch("/api/auth/state", { credentials: "same-origin", headers: { accept: "application/json" } })
    .then((response) => (response.ok ? response.json() : Promise.reject(new Error(String(response.status)))))
    .then((body: { brand?: unknown }) => {
      const brand = body.brand ? parseBrand(body.brand) : NEUTRAL_BRAND;
      const kept = writeCache(brand);
      useBrandStore.setState({ brand, ready: true, kept });
      applyBrand(brand);
      return brand;
    })
    .catch(() => {
      useBrandStore.setState({ ready: true });
      return currentBrand();
    });
  return pending;
}

// The page starts with the kept (or neutral) brand painted, then asks the server.
if (typeof document !== "undefined") {
  applyBrand();
  void loadBrand();
}
