// The Mini App's calls to /api/hr/tma/* (contract: ./types.ts). Identity is never decided here: inside Telegram every
// call carries the signed initData (`Authorization: tma …`, verified by the server with the bot's HMAC); in a plain
// browser on the local stand, `?dev=<telegramId>` sends `X-Tma-Dev` — the server honours it only with HR_TMA_DEV=1.
import { retrieveRawInitData } from "@telegram-apps/sdk";
import { t } from "@/i18n";
import type { Board, CheckBody, Correction, CorrectionBody, HrLeaveRequest, LeaveBody, LeaveData, LeaveRequest, Me, Month, Requests, Task, Tasks, Today } from "./types";

const BASE = "/api/hr/tma";
const DEV_KEY = "tma.dev";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public extra: Record<string, unknown> = {}) {
    super(message);
  }
}

function initData(): string | undefined {
  try {
    return retrieveRawInitData() || undefined;
  } catch {
    return undefined;
  }
}

function devId(): string | undefined {
  const fromUrl = new URLSearchParams(window.location.search).get("dev");
  try {
    if (fromUrl) sessionStorage.setItem(DEV_KEY, fromUrl);
    return fromUrl ?? sessionStorage.getItem(DEV_KEY) ?? undefined;
  } catch {
    return fromUrl ?? undefined;
  }
}

function identity(headers: Record<string, string>): Record<string, string> {
  const raw = initData();
  if (raw) headers.authorization = `tma ${raw}`;
  else {
    const dev = devId();
    if (dev) headers["x-tma-dev"] = dev;
  }
  return headers;
}

/** A mark's selfie as a data: URL (the page's CSP allows data: images, not blob:); null when there is none. */
async function photo(sessionId: number, side: "in" | "out"): Promise<string | null> {
  const response = await fetch(`${BASE}/photo/${sessionId}/${side}`, { headers: identity({}), credentials: "omit" }).catch(() => null);
  if (!response || !response.ok) return null;
  const blob = await response.blob();
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : null);
    reader.onerror = () => resolve(null);
    reader.readAsDataURL(blob);
  });
}

async function call<T>(path: string, init: { method?: "GET" | "POST"; body?: unknown } = {}): Promise<T> {
  const headers = identity({ accept: "application/json" });
  if (init.body !== undefined) headers["content-type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`${BASE}/${path}`, {
      method: init.method ?? "GET",
      headers,
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      credentials: "omit",
    });
  } catch {
    throw new ApiError(0, "network", t("error.network"));
  }
  const body = (await response.json().catch(() => ({}))) as Record<string, unknown>;
  if (!response.ok) {
    const { error, code, ...extra } = body as { error?: string; code?: string };
    throw new ApiError(response.status, code ?? String(response.status), error || t("error.generic"), extra);
  }
  return body as T;
}

const q = (params: Record<string, string | number | undefined>) => {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") s.set(k, String(v));
  const text = s.toString();
  return text ? `?${text}` : "";
};

export const api = {
  me: () => call<Me>("me"),
  today: () => call<Today>("today"),
  checkin: (body: CheckBody) => call<Today>("checkin", { method: "POST", body }),
  checkout: (body: CheckBody) => call<Today>("checkout", { method: "POST", body }),
  photo,
  month: (month?: string) => call<Month>(`month${q({ month })}`),
  requests: () => call<Requests>("requests"),
  createCorrection: (body: CorrectionBody) => call<Correction>("corrections", { method: "POST", body }),
  board: () => call<Board>("hr/today"),
  hrMonth: (employee: number, month?: string) => call<Month>(`hr/month${q({ employee, month })}`),
  hrCorrections: (status: "PENDING" | "ALL" = "PENDING") => call<{ items: Correction[] }>(`hr/corrections${q({ status })}`),
  approve: (id: number, note?: string) => call<Correction>(`hr/corrections/${id}/approve`, { method: "POST", body: { note: note ?? "" } }),
  reject: (id: number, note: string) => call<Correction>(`hr/corrections/${id}/reject`, { method: "POST", body: { note } }),
  leave: () => call<LeaveData>("leave"),
  askLeave: (body: LeaveBody) => call<{ request: LeaveRequest }>("leave", { method: "POST", body }),
  cancelLeave: (id: number) => call<{ request: LeaveRequest }>(`leave/${id}/cancel`, { method: "POST", body: {} }),
  hrLeave: (status: "PENDING" | "ALL" = "PENDING") => call<{ items: HrLeaveRequest[] }>(`hr/leave${q({ status })}`),
  decideLeave: (id: number, action: "approve" | "reject", note = "") => call<{ request: HrLeaveRequest }>(`hr/leave/${id}/${action}`, { method: "POST", body: { note } }),
  tasks: () => call<Tasks>("tasks"),
  taskDone: (id: number) => call<Task>(`tasks/${id}/done`, { method: "POST", body: {} }),
};

export const keys = {
  me: ["me"] as const,
  today: ["today"] as const,
  photo: (id: number, side: "in" | "out") => ["photo", id, side] as const,
  month: (m?: string) => ["month", m ?? ""] as const,
  requests: ["requests"] as const,
  board: ["board"] as const,
  hrMonth: (id: number, m?: string) => ["hrMonth", id, m ?? ""] as const,
  hrCorrections: ["hrCorrections"] as const,
  leave: ["leave"] as const,
  hrLeave: ["hrLeave"] as const,
  tasks: ["tasks"] as const,
};
