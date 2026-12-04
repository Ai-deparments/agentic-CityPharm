// Thin, failure-tolerant bridge over @telegram-apps/sdk.
// Outside Telegram (plain browser, Playwright) every call degrades to a no-op so the UI can be developed and tested.
// SECURITY: nothing here is an identity. `initDataRaw` is only ever forwarded to the server, which verifies the HMAC
// (CANDIDATE_SECURITY_MODEL §2); `user` is display-only (D6: initDataUnsafe is never trusted).
import {
  backButton,
  closingBehavior,
  hapticFeedback,
  init,
  locationManager,
  openLink,
  mainButton,
  miniApp,
  popup,
  requestContact,
  retrieveLaunchParams,
  retrieveRawInitData,
  themeParams,
  viewport,
} from "@telegram-apps/sdk";

export interface TelegramDisplayUser {
  firstName: string;
  lastName?: string;
  username?: string;
}

export interface TelegramEnv {
  /** True only when launch parameters were supplied by a Telegram client. */
  inTelegram: boolean;
  /** Signed init data string to send to the server exactly once; undefined outside Telegram. */
  initDataRaw?: string;
  /** Deep-link parameter as the client reports it. Routing hint only — the server reads it from the signed initData. */
  startParam?: string;
  /** Display only. */
  user?: TelegramDisplayUser;
}

const quiet = <T>(fn: () => T, fallback: T): T => {
  try {
    return fn();
  } catch {
    return fallback;
  }
};

function applyScheme(dark: boolean) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

/** Keeps secondary text readable on unusual Telegram themes (UX §2.5): only adopt hint_color when it is set. */
function applyHint() {
  const hint = quiet(() => themeParams.hintColor(), undefined);
  if (hint) document.documentElement.style.setProperty("--tma-hint", hint);
}

function devEnv(): TelegramEnv {
  const params = new URLSearchParams(window.location.search);
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  const forced = params.get("theme");
  applyScheme(forced ? forced === "dark" : media.matches);
  return {
    inTelegram: false,
    startParam: params.get("startapp") ?? undefined,
    user: { firstName: "Dilnoza", lastName: "Karimova", username: "dilnoza_k" },
  };
}

/** Launch parameters exist only inside a Telegram client; reading them throws elsewhere. */
function readLaunch() {
  try {
    const launch = retrieveLaunchParams(true);
    init();
    return launch;
  } catch {
    return null;
  }
}

const text = (value: unknown): string | undefined => (typeof value === "string" && value ? value : undefined);

export function bootTelegram(): TelegramEnv {
  const launch = readLaunch();
  if (!launch) return devEnv();

  quiet(() => miniApp.mountSync(), undefined);
  quiet(() => themeParams.mountSync(), undefined);
  quiet(() => themeParams.bindCssVars(), undefined);
  quiet(() => backButton.mount(), undefined);
  quiet(() => mainButton.mount(), undefined);
  quiet(() => closingBehavior.mount(), undefined);
  quiet(() => miniApp.ready(), undefined);
  void quiet(() => viewport.mount().then(() => quiet(() => viewport.expand(), undefined)), Promise.resolve()).catch(() => undefined);

  const syncTheme = () => {
    applyScheme(quiet(() => themeParams.isDark(), false));
    applyHint();
  };
  syncTheme();
  quiet(() => themeParams.state.sub(syncTheme), undefined);

  const tgUser = launch.tgWebAppData?.user;
  return {
    inTelegram: true,
    initDataRaw: quiet(() => retrieveRawInitData(), undefined),
    // DEV builds also accept ?startapp= from the page URL (dev-bot web_app button); production reads only what Telegram supplies.
    startParam: launch.tgWebAppStartParam ?? (import.meta.env.DEV ? (new URLSearchParams(window.location.search).get("startapp") ?? undefined) : undefined),
    user: tgUser ? { firstName: text(tgUser.firstName) ?? "", lastName: text(tgUser.lastName), username: text(tgUser.username) } : undefined,
  };
}

export const tg = {
  showBack(onClick: () => void): () => void {
    if (!quiet(() => backButton.isMounted(), false)) return () => undefined;
    quiet(() => backButton.show(), undefined);
    const off = quiet(() => backButton.onClick(onClick), () => undefined);
    return () => {
      quiet(off, undefined);
      quiet(() => backButton.hide(), undefined);
    };
  },
  hasNativeMainButton: () => quiet(() => mainButton.isMounted(), false),
  setMainButton(params: { text: string; visible: boolean; enabled: boolean; loading: boolean; danger?: boolean; dark: boolean }) {
    const bg = params.danger ? "#E72925" : params.dark ? "#27A174" : "#121828";
    quiet(
      () =>
        mainButton.setParams({
          text: params.text,
          isVisible: params.visible,
          isEnabled: params.enabled,
          isLoaderVisible: params.loading,
          backgroundColor: bg,
          textColor: "#FFFFFF",
        }),
      undefined,
    );
  },
  onMainButton: (fn: () => void): (() => void) => quiet(() => mainButton.onClick(fn), () => undefined),
  haptic(kind: "light" | "success" | "error") {
    quiet(() => (kind === "light" ? hapticFeedback.impactOccurred("light") : hapticFeedback.notificationOccurred(kind)), undefined);
  },
  setClosingConfirmation(on: boolean) {
    quiet(() => (on ? closingBehavior.enableConfirmation() : closingBehavior.disableConfirmation()), undefined);
  },
  /** Binary, irreversible confirmations (UX §3.2). Falls back to window.confirm outside Telegram. */
  async confirm(message: string, confirmLabel: string, cancelLabel: string): Promise<boolean> {
    if (quiet(() => popup.show.isAvailable(), false)) {
      const id = await popup
        .show({ message, buttons: [{ id: "ok", type: "destructive", text: confirmLabel }, { id: "cancel", type: "default", text: cancelLabel }] })
        .catch(() => null);
      return id === "ok";
    }
    return window.confirm(message);
  },
  /** A web page outside the Mini App (Telegram's in-app browser), else a new tab. */
  openLink(url: string) {
    if (quiet(() => openLink.isAvailable(), false)) {
      quiet(() => openLink(url), undefined);
      return;
    }
    window.open(url, "_blank", "noopener");
  },
  /** Where the phone is, for the branch check: Telegram's LocationManager (Bot API 8.0) inside Telegram, else the
   *  browser's geolocation. null when it cannot be had (no permission, no GPS, timeout). Only sent to our server. */
  async location(): Promise<{ lat: number; lon: number; accuracy?: number } | null> {
    try {
      if (quiet(() => locationManager.mount.isAvailable(), false)) {
        if (!quiet(() => locationManager.isMounted(), false)) await locationManager.mount();
        if (quiet(() => locationManager.requestLocation.isAvailable(), false)) {
          const raw = (await locationManager.requestLocation()) as Record<string, unknown> | null;
          const lat = Number(raw?.latitude);
          const lon = Number(raw?.longitude);
          if (Number.isFinite(lat) && Number.isFinite(lon)) {
            const acc = Number(raw?.horizontalAccuracy ?? raw?.horizontal_accuracy);
            return { lat, lon, accuracy: Number.isFinite(acc) ? acc : undefined };
          }
        }
      }
    } catch {
      /* fall back to the browser */
    }
    if (!("geolocation" in navigator)) return null;
    return new Promise((resolve) => {
      navigator.geolocation.getCurrentPosition(
        (p) => resolve({ lat: p.coords.latitude, lon: p.coords.longitude, accuracy: p.coords.accuracy }),
        () => resolve(null),
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
      );
    });
  },
  canOpenLocationSettings: () => quiet(() => locationManager.openSettings.isAvailable(), false),
  openLocationSettings() {
    quiet(() => locationManager.openSettings(), undefined);
  },
  isDark: () => document.documentElement.dataset.theme === "dark",
  canRequestPhone: () => quiet(() => requestContact.isAvailable(), false),
  /** Asks Telegram to share the user's phone. The value is a form pre-fill only: the server must verify the contact itself. */
  async requestPhone(): Promise<string | null> {
    try {
      const result = await requestContact();
      const phone = result.contact.phone_number;
      return phone.startsWith("+") ? phone : `+${phone}`;
    } catch {
      return null;
    }
  },
};
