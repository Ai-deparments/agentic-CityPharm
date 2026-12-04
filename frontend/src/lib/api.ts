/* Talking to the pages' server as the person signed in (docs/web-access.md). The session cookie travels by itself
   and no script can read it. A change carries the session's CSRF value (from /api/auth/me or the sign-in answer),
   which only this site's pages can learn. Before the company's first web account exists, the one-time key printed in
   the terminal opens the pages instead: it arrives in the address (#t=…), is kept for this tab only, and goes as a
   header — never a cookie, so another site can neither send it nor read it. */
import type { Lang } from "./i18n";

/** A refusal or a failure: the server's sentence (in the page's language), its code (setup_text keys), and what
 *  the server adds for a person fixing it (`detail`: a command's output, say). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;

  constructor(message: string, status: number, code = "", detail = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

/** /api/auth/state: what the sign-in page needs — no secrets, no account names. */
export interface AuthState {
  company: string;
  lang: Lang;
  local: boolean;
  accounts: boolean;
  database: boolean;
  signed_in: boolean;
  must_change_password: boolean;
}

/** /api/auth/me: who is signed in and what they may do (agentco/auth.describe). */
export interface Me {
  realm: "staff" | "operator" | "member";
  id: number | null;
  name: string;
  username: string | null;
  roles: string[];
  permissions: string[];
  /** The departments this account is limited to; null (or absent, from an older server): every department. */
  departments?: string[] | null;
  must_change_password: boolean;
  csrf: string | null;
  local?: boolean;
}

const TOKEN = "agentco-token";
const held = { key: "", csrf: "" };

/** The one-time key: from the address (then kept for this tab and taken out of the address), else the one kept. */
export function readKey(): string {
  const found = window.location.hash.match(/(?:^#|&)t=([^&]+)/);
  if (found) {
    try {
      window.sessionStorage.setItem(TOKEN, found[1]);
    } catch {
      /* a private window: this page only */
    }
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
    held.key = found[1];
  } else {
    try {
      held.key = window.sessionStorage.getItem(TOKEN) || "";
    } catch {
      held.key = "";
    }
  }
  return held.key;
}

/** The one-time key this tab holds ("" when none): an EventSource cannot send headers, so its address carries it. */
export function heldKey(): string {
  return held.key;
}

export function forgetKey(): void {
  try {
    window.sessionStorage.removeItem(TOKEN);
  } catch {
    /* nothing kept */
  }
  held.key = "";
}

/** The session's CSRF value, for the changes this page sends. */
export function setCsrf(value: string | null | undefined): void {
  held.csrf = value || "";
}

/** Who asks may say who they are: the one-time key while it opens anything, the CSRF value on a change. */
function headers(change: boolean, type = "application/json"): Record<string, string> {
  const out: Record<string, string> = {};
  if (change) out["Content-Type"] = type;
  if (held.key) out["X-Agentco-Token"] = held.key;
  if (change && held.csrf) out["X-CSRF-Token"] = held.csrf;
  return out;
}

/** The server answers refusals in the page's language when it is asked (?lang=). */
function inLang(path: string, lang?: Lang): string {
  return lang ? `${path}${path.includes("?") ? "&" : "?"}lang=${lang}` : path;
}

async function send<T>(path: string, init: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError("the server did not answer", 0, "network");
  }
  const data = (await res.json().catch(() => ({}))) as { error?: string; code?: string; detail?: string };
  if (!res.ok) throw new ApiError(data.error || res.statusText, res.status, data.code || "", data.detail || "");
  return data as T;
}

export function getJson<T>(path: string, lang?: Lang): Promise<T> {
  return send<T>(inLang(path, lang), { headers: headers(false) });
}

export function postJson<T>(path: string, body: unknown, lang?: Lang): Promise<T> {
  return send<T>(inLang(path, lang), { method: "POST", headers: headers(true), body: JSON.stringify(body ?? {}) });
}

/** A file as the request's body (an upload): its bytes as they are, never a form. */
export function postFile<T>(path: string, file: Blob): Promise<T> {
  return send<T>(path, { method: "POST", headers: headers(true, "application/octet-stream"), body: file });
}

/** A file the server makes from what the page sends (a list as Excel): its bytes, or the refusal as ApiError. */
export async function postForFile(path: string, body: unknown): Promise<Blob> {
  let res: Response;
  try {
    res = await fetch(path, { method: "POST", headers: headers(true), body: JSON.stringify(body ?? {}) });
  } catch {
    throw new ApiError("the server did not answer", 0, "network");
  }
  if (!res.ok) {
    const data = (await res.json().catch(() => ({}))) as { error?: string; code?: string };
    throw new ApiError(data.error || res.statusText, res.status, data.code || "");
  }
  return res.blob();
}

/** Who is signed in (and this session's CSRF value), or null. */
export async function loadMe(): Promise<Me | null> {
  try {
    const me = await getJson<Me>("/api/auth/me");
    setCsrf(me.csrf);
    return me;
  } catch {
    return null;
  }
}
