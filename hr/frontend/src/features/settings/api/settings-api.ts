// Settings module — typed async services. Company, offices, departments, job titles and work schedules go to
// /api/hr/* (core_views.py); the password goes to the platform's own /api/auth/password. Roles are the server's
// (./permissions.ts); integrations, subscription/billing and notification preferences go to /api/hr/settings/* (the
// workspace module: hrapp/apps/hr/workspace). The plan catalogue (./data/seed PLANS) is static product configuration.
import { HttpError, get, post } from "@/lib/http";
import { t } from "@/i18n";
import type { GeoZoneInput } from "@/features/attendance/components/geo-zone-fields";
import type {
  BillingRecord,
  CompanyInfo,
  Department,
  Integration,
  JobTitle,
  NotificationPreference,
  Office,
  PermissionLevel,
  PermissionScope,
  Role,
  Subscription,
  WorkSchedule,
} from "../data/types";

// The server's ids are numbers; the pages compare and route by string ids, so every row is given its id as text here.
type Wire<T> = Omit<T, "id"> & { id: number | string };
const withId = <T extends { id: string }>(row: Wire<T>): T => ({ ...row, id: String(row.id) }) as unknown as T;
const items = async <T extends { id: string }>(path: string, query: Record<string, string> = {}) =>
  (await get<{ items: Wire<T>[] }>(path, query)).items.map((row) => withId<T>(row));
const send = async <T extends { id: string }>(path: string, body: unknown) => withId<T>(await post<Wire<T>>(path, body));
const done = async (path: string, body: unknown): Promise<void> => {
  await post<unknown>(path, body);
};

// ---- Company (GET company / POST company/change) -----------------------------
export async function getCompany(): Promise<CompanyInfo> {
  return { ...(await get<CompanyInfo>("company")), id: "company" };
}
export async function updateCompany(patch: Partial<Omit<CompanyInfo, "id">>): Promise<CompanyInfo> {
  return { ...(await post<CompanyInfo>("company/change", patch)), id: "company" };
}

// ---- Offices (GET offices / POST offices/{create,change,remove,headquarters}) --
/** `geo` saves the office's attendance place with it (geo-zone-fields.tsx); left out = the place is not touched. */
export type OfficeInput = Omit<Office, "id" | "geo" | "hasImage" | "hasVideo"> & { geo?: GeoZoneInput | null };
export const listOffices = () => items<Office>("offices");
export const createOffice = (input: OfficeInput) => send<Office>("offices/create", input);
export const updateOffice = (id: string, patch: Partial<OfficeInput>) => send<Office>("offices/change", { id, ...patch });
export const deleteOffice = (id: string) => done("offices/remove", { id });
export const setHeadquarters = (id: string) => done("offices/headquarters", { id });

// ---- Departments (GET departments / POST departments/{create,change,remove}) ---
type DepartmentWire = Omit<Department, "id" | "parentId"> & { id: number | string; parentId: number | string | null };
const toDepartment = (row: DepartmentWire): Department => ({ ...row, id: String(row.id), parentId: row.parentId === null ? null : String(row.parentId) });
export type DepartmentInput = Omit<Department, "id">;
export const listDepartments = async () => (await get<{ items: DepartmentWire[] }>("departments")).items.map(toDepartment);
export const createDepartment = async (input: DepartmentInput) => toDepartment(await post<DepartmentWire>("departments/create", input));
export const updateDepartment = async (id: string, patch: Partial<DepartmentInput>) => toDepartment(await post<DepartmentWire>("departments/change", { id, ...patch }));
/** Removes a department; the server moves its children up to its parent. */
export const deleteDepartment = (id: string) => done("departments/remove", { id });

// ---- Job titles (GET job-titles?search= / POST job-titles/{create,change,remove})
export interface JobTitleQuery {
  search?: string;
}
export type JobTitleInput = Omit<JobTitle, "id" | "employees"> & { employees?: number };
export const listJobTitles = (query: JobTitleQuery = {}) => items<JobTitle>("job-titles", query.search?.trim() ? { search: query.search.trim() } : {});
export const createJobTitle = (input: JobTitleInput) => send<JobTitle>("job-titles/create", input);
export const updateJobTitle = (id: string, patch: Partial<JobTitleInput>) => send<JobTitle>("job-titles/change", { id, ...patch });
export const deleteJobTitle = (id: string) => done("job-titles/remove", { id });

// ---- Work schedules (GET work-schedules?search= / POST work-schedules/{create,change,remove,default})
export type WorkScheduleInput = Omit<WorkSchedule, "id">;
export const listWorkSchedules = (search = "") => items<WorkSchedule>("work-schedules", search.trim() ? { search: search.trim() } : {});
export const createWorkSchedule = (input: WorkScheduleInput) => send<WorkSchedule>("work-schedules/create", input);
export const updateWorkSchedule = (id: string, patch: Partial<WorkScheduleInput>) => send<WorkSchedule>("work-schedules/change", { id, ...patch });
export const deleteWorkSchedule = (id: string) => done("work-schedules/remove", { id });
export const setDefaultWorkSchedule = (id: string) => done("work-schedules/default", { id });

// ---- Roles & permissions (GET/POST /api/hr/roles…: ./permissions.ts, the auth module) ----
export * from "./permissions";

// ---- Integrations (GET settings/integrations / POST settings/integrations/connect) ----
// The catalogue (name, category, copy, logo) and the connected flag both come from the server (workspace/services.py),
// so the page holds no hardcoded list. There is no real OAuth: connect records the flag.
export const listIntegrations = () => items<Integration>("settings/integrations");
export const setIntegrationConnected = (id: string, connected: boolean) =>
  send<Integration>("settings/integrations/connect", { id, connected });

// ---- Subscription + billing (GET settings/{subscription,billing} / POST settings/subscription/subscribe) ----
// A fresh company has no plan (planId ""), no price and an empty history — the page shows those honest states. The plan
// catalogue (PLANS) stays static product config in ./data/seed.
export const getSubscription = () => get<Subscription>("settings/subscription");
export const listBillingHistory = () => items<BillingRecord>("settings/billing");
export const subscribe = (input: Omit<Subscription, "id">) =>
  post<Subscription>("settings/subscription/subscribe", input);

// ---- Password (the platform's account: POST /api/auth/password {current, new}) ----
/** The platform's sign-in API lives outside /api/hr, so this one call is made here: the session's CSRF value, then the change. */
export async function changePassword(input: { oldPassword: string; newPassword: string }): Promise<void> {
  const me = await fetch("/api/auth/me", { credentials: "same-origin", headers: { accept: "application/json" } });
  const csrf = ((await me.json().catch(() => ({}))) as { csrf?: string }).csrf ?? "";
  const response = await fetch("/api/auth/password", {
    method: "POST",
    credentials: "same-origin",
    headers: { "content-type": "application/json", accept: "application/json", "X-CSRF-Token": csrf },
    body: JSON.stringify({ current: input.oldPassword, new: input.newPassword }),
  });
  if (response.ok) return;
  const body = (await response.json().catch(() => ({}))) as { error?: string; code?: string };
  if (body.code === "auth.current_wrong") throw new HttpError(response.status, body.code, t("settings.password.oldIncorrect"));
  throw new HttpError(response.status, body.code ?? "error", body.error ?? t("settings.password.toast.failed"));
}

// ---- Notifications (GET settings/notifications / POST settings/notifications/save) ----
// The catalogue (title, description) and each switch come from the server; the switches are the signed-in account's own.
export const listNotificationPreferences = () => items<NotificationPreference>("settings/notifications");
export async function saveNotificationPreferences(next: NotificationPreference[]): Promise<NotificationPreference[]> {
  const body = { items: next.map((n) => ({ id: n.id, enabled: n.enabled })) };
  return (await post<{ items: NotificationPreference[] }>("settings/notifications/save", body)).items;
}
