// Employees feature types. The shared `Employee` (from @/data/people) is the base record; the detail
// page adds profile, job, payroll and document information that only this module reads.
import type { Employee, EmployeeStatus, EmploymentType } from "@/data/people";
import { t, tEnum } from "@/i18n";

export type { Employee, EmployeeStatus, EmploymentType };

export type MaritalStatus = "Single" | "Married" | "Divorced" | "Widowed";
export type BirthdayVisibility = "EVERYONE" | "TEAM" | "NOBODY";
export type DocumentKind = "PERSONAL" | "PAYSLIP";

export interface EmployeeAddress {
  primary: string;
  country: string;
  state: string;
  city: string;
  postCode: string;
}

export interface EmergencyContact {
  fullName: string;
  phone: string;
}

export interface JobTimelineEntry {
  id: string;
  effectiveDate: string; // ISO
  jobTitle: string;
  positionType: string;
  employmentType: EmploymentType;
  lineManager: string; // "@handle"
}

export interface ContractEntry {
  id: string;
  number: string;
  name: string;
  type: string;
  startDate: string; // ISO
  endDate: string | null;
}

export interface PayComponent {
  id: string;
  label: string;
  amount: number;
}

export interface EmployeePayroll {
  salary: number;
  recurring: PayComponent[];
  oneOff: PayComponent[];
  offset: number;
  jobDate: string; // ISO
  geofencingDate: string | null;
  lastWorkingDate: string | null;
}

export interface EmployeeDocument {
  id: string;
  kind: DocumentKind;
  name: string;
  sizeKb: number;
  uploadedAt: string; // ISO
  /** The server keeps this document's bytes (false: an older name-only row, nothing to download). */
  hasFile?: boolean;
}

export interface WorkSchedule {
  name: string;
  days: string;
  hoursPerWeek: number;
}

export interface EmployeeRecord extends Employee {
  legalName: string;
  maritalStatus: MaritalStatus | null;
  nationality: string;
  personalTaxId: string;
  socialInsurance: string;
  healthInsurance: string;
  timezone: string;
  birthdayVisibility: BirthdayVisibility;
  address: EmployeeAddress;
  emergencyContact: EmergencyContact;
  jobTimeline: JobTimelineEntry[];
  contracts: ContractEntry[];
  workSchedule: WorkSchedule;
  payroll: EmployeePayroll;
  documents: EmployeeDocument[];
  /** The staff list row (Telegram binding) behind this person; null when unknown or not shown to this account. */
  staffId?: number | null;
  /** Odoo's work phone (the person's own is `phone`). */
  workPhone: string;
  /** From Odoo or added by hand; the fields Odoo owns (closed here); archived / deleted in Odoo. */
  source: "odoo" | "manual";
  locked: string[];
  odooArchived: boolean;
}

export type EmployeeSource = "" | "odoo" | "manual" | "odooArchived";

export interface EmployeeFilters {
  query: string;
  office: string;
  jobTitle: string;
  status: EmployeeStatus | "";
  source: EmployeeSource;
}

export const EMPTY_FILTERS: EmployeeFilters = { query: "", office: "", jobTitle: "", status: "", source: "" };

export const SOURCE_OPTIONS: { value: EmployeeSource; label: string }[] = [
  { value: "", label: t("common.source.all") },
  { value: "odoo", label: t("common.source.filterOdoo") },
  { value: "manual", label: t("common.source.filterManual") },
  { value: "odooArchived", label: t("common.source.filterArchived") },
];

export const STATUS_OPTIONS: { value: EmployeeStatus | ""; label: string }[] = [
  { value: "", label: t("common.label.allStatus") },
  { value: "ACTIVE", label: tEnum("common.employeeStatus", "ACTIVE") },
  { value: "ON_BOARDING", label: tEnum("common.employeeStatus", "ON_BOARDING") },
  { value: "PROBATION", label: tEnum("common.employeeStatus", "PROBATION") },
  { value: "ON_LEAVE", label: tEnum("common.employeeStatus", "ON_LEAVE") },
];

export const NATIONALITIES = ["Oʻzbekiston", "Qozogʻiston", "Qirgʻiziston", "Tojikiston", "Turkmaniston", "Rossiya", "Turkiya"] as const;
export const MARITAL_STATUSES: MaritalStatus[] = ["Single", "Married", "Divorced", "Widowed"];
export const MARITAL_STATUS_OPTIONS: { value: MaritalStatus; label: string }[] = MARITAL_STATUSES.map((value) => ({ value, label: tEnum("employees.maritalStatus", value) }));
export const TIMEZONES = [
  "GMT +05:00 Toshkent, Samarqand, Buxoro",
  "GMT +06:00 Almati, Bishkek",
  "GMT +03:00 Moskva, Istanbul",
  "GMT +00:00 London, Dublin, Lissabon",
  "GMT -05:00 Nyu-York, Toronto",
] as const;
export const BIRTHDAY_VISIBILITY_OPTIONS: { value: BirthdayVisibility; label: string }[] = (["EVERYONE", "TEAM", "NOBODY"] as const).map((value) => ({
  value,
  label: tEnum("employees.birthdayVisibility", value),
}));
