// The company this Mini App belongs to: its name, letters, colour, logo and currency — never written in the code.
// GET /api/auth/state is public (the Mini App opens without a web sign-in) and its `brand` is what company.yaml says;
// asked once here. Until it answers: a neutral «HR» in a neutral blue (the last answer is kept in this WebView, so a
// reopen starts with the right colour). Same contract as the HR pages' src/lib/brand.ts.
import { useSyncExternalStore } from "react";

export interface Brand {
  name: string;
  short: string;
  color: string;
  logo: boolean;
  company: string;
  timezone: string;
  currency: string;
}

const CACHE_KEY = "hr.brand";
export const LOGO_URL = "/brand/logo";

const NEUTRAL: Brand = { name: "HR", short: "HR", color: "#2d4bd8", logo: false, company: "", timezone: "", currency: "UZS" };

const text = (value: unknown, max = 80) => (typeof value === "string" ? value.trim().slice(0, max) : "");

function parse(raw: unknown): Brand {
  const b = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const color = text(b.color, 7);
  const currency = text(b.currency, 3).toUpperCase();
  return {
    name: text(b.name) || NEUTRAL.name,
    short: text(b.short, 3) || NEUTRAL.short,
    color: /^#[0-9a-f]{6}$/i.test(color) ? color.toLowerCase() : NEUTRAL.color,
    logo: b.logo === true,
    company: text(b.company, 120),
    timezone: text(b.timezone, 64),
    currency: /^[A-Z]{3}$/.test(currency) ? currency : NEUTRAL.currency,
  };
}

function readCache(): Brand | null {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    return raw ? parse(JSON.parse(raw)) : null;
  } catch {
    return null;
  }
}

let brand: Brand = readCache() ?? NEUTRAL;
const listeners = new Set<() => void>();

export const currentBrand = (): Brand => brand;

/** The brand in a component; re-renders when the server's answer arrives. */
export function useBrand(): Brand {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => brand,
  );
}

/** White or near-black on the brand colour, whichever reads better. */
function onColor(hex: string): string {
  const channel = (i: number) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5) > 0.45 ? "#0a0e1a" : "#ffffff";
}

let titlePart = "";

/** The tab / WebView title: "<part> — <brand name>". */
export function setPageTitle(part = titlePart): void {
  titlePart = part;
  document.title = part ? `${part} — ${brand.name}` : brand.name;
}

function apply(): void {
  const root = document.documentElement;
  root.style.setProperty("--brand-color", brand.color);
  root.style.setProperty("--brand-on", onColor(brand.color));
  setPageTitle();
  if (brand.logo) {
    const link = document.querySelector<HTMLLinkElement>('link[rel~="icon"]');
    if (link) {
      link.removeAttribute("type");
      link.href = LOGO_URL;
    }
  }
}

/** "soʻm" for UZS (the Mini App is in Uzbek), else the ISO code. */
export const currencyUnit = (currency: string = brand.currency): string => (currency === "UZS" ? (document.documentElement.lang === "ru" ? "сум" : "soʻm") : currency);

let asked = false;

export function loadBrand(): void {
  if (asked) return;
  asked = true;
  fetch("/api/auth/state", { credentials: "same-origin", headers: { accept: "application/json" } })
    .then((response) => (response.ok ? response.json() : Promise.reject(new Error(String(response.status)))))
    .then((body: { brand?: unknown }) => {
      if (!body.brand) return;
      brand = parse(body.brand);
      try {
        localStorage.setItem(CACHE_KEY, JSON.stringify(brand));
      } catch {
        /* storage unavailable: next open starts neutral again */
      }
      apply();
      listeners.forEach((listener) => listener());
    })
    .catch(() => {
      /* the neutral (or kept) brand stays */
    });
}

if (typeof document !== "undefined") {
  apply();
  loadBrand();
}
