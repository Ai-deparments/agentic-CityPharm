// The shared person type and its labels. The people themselves, departments, offices, job titles and schedules come
// from the server through `@/lib/directory` (no invented people live in the front end any more).

export type EmployeeStatus = "ACTIVE" | "ON_BOARDING" | "PROBATION" | "ON_LEAVE";
export type EmploymentType = "Fulltime" | "Parttime" | "Contractor";
export type AvatarTint = "green" | "blue" | "violet" | "orange" | "teal" | "yellow";

export interface Employee {
  /** The server's id, as text. */
  id: string;
  /** The former mock id (emp-001…) of a row seeded from the old demo data; null for real people. */
  legacyId?: string | null;
  employeeNo: string;
  name: string;
  email: string;
  phone: string;
  jobTitle: string;
  department: string;
  office: string;
  status: EmployeeStatus;
  employmentType: EmploymentType;
  gender: "Female" | "Male";
  managerId: string | null;
  joinDate: string; // ISO date
  birthDate: string; // ISO date
  accountStatus: "ACTIVATED" | "NEED_INVITATION";
  avatarTint: AvatarTint;
}

/** Display labels (Uzbek). Prefer `tEnum("common.employeeStatus", status)` from `@/i18n`; kept for existing callers. */
export const EMPLOYEE_STATUS_LABEL: Record<EmployeeStatus, string> = {
  ACTIVE: "Faol",
  ON_BOARDING: "Moslashuvda",
  PROBATION: "Sinov muddati",
  ON_LEAVE: "Taʼtilda",
};

export const EMPLOYMENT_TYPES: EmploymentType[] = ["Fulltime", "Parttime", "Contractor"];

export { employeeById } from "@/lib/directory";

// Kept for documents/* (changed on another branch), which still imports these names: live views of the directory —
// the two lists are refilled in place whenever the directory answers, CURRENT_USER.id is the signed-in person's id.
export { LIVE_OFFICES as OFFICES, LIVE_DEPARTMENTS as DEPARTMENTS, CURRENT_USER } from "@/lib/directory";
