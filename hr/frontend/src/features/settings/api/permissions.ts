// Settings → Permissions data (auth agent): the roles, their section matrix, scope and members, read from and changed
// through /api/hr/roles* (hrapp/apps/hr/auth). Same names and shapes as the roles block of settings-api.ts, which
// they replace; the server holds the rules (who may change what) and answers 403 with a message when it refuses.
import { get, post, HttpError } from "@/lib/http";
import type { PermissionLevel, PermissionScope, Role } from "../data/types";

/** The server's section keys by the labels the matrix page draws (data/seed.ts PERMISSION_SECTIONS). */
const SECTION_KEYS: Record<string, string> = {
  "Profile Picture": "profile_picture",
  "Personal Info": "personal_info",
  Address: "address",
  "Emergency Contact": "emergency_contact",
  "Offboarding Details": "offboarding",
  "Bank Info": "bank_info",
  "Job Information": "job_information",
  "Work Schedule": "work_schedule",
  "Time Off": "time_off",
  Attendance: "attendance",
  Payroll: "payroll",
  Documents: "documents",
};
const SECTION_LABELS: Record<string, string> = Object.fromEntries(Object.entries(SECTION_KEYS).map(([label, key]) => [key, label]));

/** A section as the server names it, from either spelling. */
export const sectionKey = (section: string) => SECTION_KEYS[section] ?? section;

export interface RoleMember {
  userId: number;
  displayName: string;
  employeeId: number | null;
  employeeLegacyId: string | null;
}

interface ApiRole {
  id: number;
  key: string;
  name: string;
  description: string;
  isDefault: boolean;
  isBuiltin: boolean;
  immutable: boolean;
  scope: PermissionScope;
  permissions: Record<string, PermissionLevel>;
  memberCount: number;
  members: RoleMember[];
}

/** A role as the pages read it, plus what the server adds (its key, whether it may be edited, who holds it). */
export interface HrRole extends Role {
  key: string;
  immutable: boolean;
  isBuiltin: boolean;
  members: RoleMember[];
}

export interface PermissionSection {
  key: string;
  label: { en: string; uz: string };
  levels: PermissionLevel[];
}

/** The member's id as the pages look people up: the employee's server id, else the account. */
const memberId = (member: RoleMember) => (member.employeeId !== null ? String(member.employeeId) : `user-${member.userId}`);

function toRole(row: ApiRole): HrRole {
  return {
    id: String(row.id),
    key: row.key,
    name: row.name,
    description: row.description,
    isDefault: row.isDefault,
    isBuiltin: row.isBuiltin,
    immutable: row.immutable,
    scope: row.scope,
    // Under both spellings: the page's labels for its twelve rows, the server's keys for every section.
    permissions: Object.fromEntries(Object.entries(row.permissions).flatMap(([key, level]) => (SECTION_LABELS[key] ? [[key, level], [SECTION_LABELS[key], level]] : [[key, level]]))),
    memberIds: row.members.map(memberId),
    members: row.members,
  };
}

export type RoleInput = Pick<Role, "name" | "description">;

export async function listRoles(): Promise<HrRole[]> {
  const { items } = await get<{ items: ApiRole[] }>("roles");
  return items.map(toRole);
}

/** Every section the server knows (23), in matrix order, with its labels. */
export async function listPermissionSections(): Promise<PermissionSection[]> {
  const { sections } = await get<{ sections: PermissionSection[] }>("roles");
  return sections;
}

export async function getRole(id: string | number): Promise<HrRole> {
  return toRole(await get<ApiRole>(`roles/${encodeURIComponent(String(id))}`));
}

export async function setRolePermission(id: string | number, section: string, level: PermissionLevel): Promise<HrRole> {
  return toRole(await post<ApiRole>(`roles/${encodeURIComponent(String(id))}/permissions`, { section: sectionKey(section), level }));
}

export async function setRoleScope(id: string | number, scope: PermissionScope): Promise<HrRole> {
  return toRole(await post<ApiRole>(`roles/${encodeURIComponent(String(id))}/scope`, { scope }));
}

/** Web accounts holding an HR role (names and role keys only). */
export interface HrRoleUser {
  id: number;
  username: string;
  displayName: string;
  status: string;
  roles: string[];
  employeeId: number | null;
}
export async function listRoleUsers(): Promise<HrRoleUser[]> {
  const { items } = await get<{ items: HrRoleUser[] }>("users");
  return items;
}

// ---- Not served by the HR API ------------------------------------------------------------------------------------
// Making, renaming and removing roles, and giving a role to (or taking it from) an account, are account
// administration: on the platform that is the owner's Users page (`users.manage`, /api/auth/users), not an HR
// setting. Until the coordinator decides otherwise these refuse honestly instead of pretending to save.
const elsewhere = (what: string) => new HttpError(403, "hr.roles.platform", `${what} — bu amal platformaning "Foydalanuvchilar" sahifasida bajariladi`);

export async function createRole(_input: RoleInput): Promise<HrRole> {
  throw elsewhere("Yangi rol yaratish");
}
export async function updateRole(_id: string | number, _patch: Partial<RoleInput>): Promise<HrRole> {
  throw elsewhere("Rolni oʻzgartirish");
}
export async function deleteRole(_id: string | number): Promise<void> {
  throw elsewhere("Rolni oʻchirish");
}
export async function addRoleMember(_id: string | number, _employeeId: string): Promise<HrRole> {
  throw elsewhere("Rolga aʼzo qoʻshish");
}
export async function removeRoleMember(_id: string | number, _employeeId: string): Promise<HrRole> {
  throw elsewhere("Roldan aʼzoni olib tashlash");
}
