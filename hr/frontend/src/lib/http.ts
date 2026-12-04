// The one HTTP client of the HR pages (coordinator-owned; docs/integration/CONTRACTS.md §4).
// Same origin as Django (/api/hr/*), the platform's session cookie, X-CSRF-Token from /api/auth/me, JSON in and out.
// Errors are thrown as HttpError {status, code, message, fields}; a 401 sends the browser to /login.

export class HttpError extends Error {
  constructor(public readonly status: number, public readonly code: string, message: string, public readonly fields: Record<string, string> = {}) {
    super(message);
    this.name = "HttpError";
  }
}

let csrfToken: string | null = null;

async function readCsrf(): Promise<string> {
  if (csrfToken) return csrfToken;
  const response = await fetch("/api/auth/me", { credentials: "same-origin" });
  if (response.status === 401) redirectToLogin();
  const body = (await response.json().catch(() => ({}))) as { csrf?: string };
  csrfToken = body.csrf ?? "";
  return csrfToken;
}

function redirectToLogin(): never {
  const next = encodeURIComponent(window.location.pathname + window.location.search);
  window.location.assign(`/login?next=${next}`);
  throw new HttpError(401, "auth.required", "Kirish talab qilinadi");
}

async function parse<T>(response: Response): Promise<T> {
  if (response.status === 401) redirectToLogin();
  const text = await response.text();
  const body = text ? (JSON.parse(text) as Record<string, unknown>) : {};
  if (!response.ok) {
    throw new HttpError(response.status, String(body.code ?? "error"), String(body.error ?? body.title ?? "Xatolik yuz berdi"), (body.fields as Record<string, string>) ?? {});
  }
  return body as T;
}

const JSON_HEADERS = { "content-type": "application/json", accept: "application/json" };

/** GET /api/hr/<path>?query */
export async function get<T>(path: string, query: Record<string, string | number | boolean | null | undefined> = {}): Promise<T> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  const suffix = params.size ? `?${params}` : "";
  return parse<T>(await fetch(`/api/hr/${path}${suffix}`, { credentials: "same-origin", headers: { accept: "application/json" } }));
}

/** POST /api/hr/<path> with a JSON body; every state change on the platform is a POST (JsonOnlyMiddleware). */
export async function post<T>(path: string, body: unknown = {}, options: { idempotencyKey?: string } = {}): Promise<T> {
  const headers: Record<string, string> = { ...JSON_HEADERS, "X-CSRF-Token": await readCsrf() };
  if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;
  return parse<T>(await fetch(`/api/hr/${path}`, { method: "POST", credentials: "same-origin", headers, body: JSON.stringify(body) }));
}

/** GET /api/<path> — a platform page's own API outside /api/hr (the Staff page's /api/staff), same cookie and errors. */
export async function platformGet<T>(path: string): Promise<T> {
  return parse<T>(await fetch(`/api/${path}`, { credentials: "same-origin", headers: { accept: "application/json" } }));
}

/** POST /api/<path> with a JSON body — a platform page's own API (e.g. /api/staff/invite); the server checks its permission. */
export async function platformPost<T>(path: string, body: unknown = {}): Promise<T> {
  const headers: Record<string, string> = { ...JSON_HEADERS, "X-CSRF-Token": await readCsrf() };
  return parse<T>(await fetch(`/api/${path}`, { method: "POST", credentials: "same-origin", headers, body: JSON.stringify(body) }));
}

/** Multipart upload (documents, CVs, avatars): the file as `file`, other fields as strings. */
export async function upload<T>(path: string, file: File, fields: Record<string, string> = {}): Promise<T> {
  const form = new FormData();
  form.set("file", file);
  for (const [key, value] of Object.entries(fields)) form.set(key, value);
  return parse<T>(await fetch(`/api/hr/${path}`, { method: "POST", credentials: "same-origin", headers: { "X-CSRF-Token": await readCsrf() }, body: form }));
}

/** GET /api/hr/<path> as bytes (a download): the Blob and the file name the server gave (Content-Disposition). */
export async function fetchFile(path: string): Promise<{ blob: Blob; name: string | null }> {
  const response = await fetch(`/api/hr/${path}`, { credentials: "same-origin" });
  if (!response.ok) await parse<never>(response);
  const disposition = response.headers.get("content-disposition") ?? "";
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1];
  let name: string | null = /filename="?([^";]+)"?/i.exec(disposition)?.[1] ?? null;
  if (encoded) {
    try {
      name = decodeURIComponent(encoded);
    } catch {
      /* keep the plain name */
    }
  }
  return { blob: await response.blob(), name };
}

/** Downloads /api/hr/<path> to the person's computer under the server's name (else `fallbackName`). */
export async function download(path: string, fallbackName: string): Promise<void> {
  const { blob, name } = await fetchFile(path);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name || fallbackName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

/** Who is signed in, from the platform (/api/auth/me) plus the HR profile (/api/hr/me). */
export interface HrMe {
  user: { id: number; username: string; displayName: string; roles: string[]; permissions: string[] };
  employee: { id: number; legacyId: string | null; firstName: string; lastName: string; departmentId: number | null; managerId: number | null } | null;
  scope: "ALL" | "TEAM" | "SELF";
  /** The company's date today (yyyy-MM-dd, on the company's clock). */
  today?: string;
  can: (permission: string) => boolean;
}

export async function me(): Promise<HrMe> {
  const raw = await get<Omit<HrMe, "can">>("me");
  const set = new Set(raw.user.permissions);
  const can = (permission: string) => set.has("*") || set.has(permission) || set.has(`${permission.split(".")[0]}.*`);
  return { ...raw, can };
}

/** A v4 UUID for Idempotency-Key headers. */
export const idempotencyKey = () => crypto.randomUUID();
