// Settings module — domain types (Agent 13).
import type { AttendanceLocation } from "@/features/attendance/data/types";

export type SettingsSection =
  | "company"
  | "offices"
  | "departments"
  | "job-titles"
  | "work-schedules"
  | "permissions"
  | "integrations"
  | "hh"
  | "subscription"
  | "password"
  | "notifications";

export interface CompanyInfo {
  id: "company";
  name: string;
  website: string;
  phoneCode: string;
  phone: string;
  email: string;
  overview: string;
}

/** Where a row came from (02.12): Odoo or added by hand, the fields Odoo owns, archived in Odoo. */
export interface SourceFields {
  source?: "odoo" | "manual";
  locked?: string[];
  odooArchived?: boolean;
}

export interface Office extends SourceFields {
  id: string;
  name: string;
  country: string;
  isHq: boolean;
  active: boolean;
  employees: number;
  timezone: string;
  contactNumber: string;
  contactEmail: string;
  /** The office's attendance place (address, point on the map, radius…); null until one is saved. */
  geo?: AttendanceLocation | null;
  /** How to get there, sent to a candidate invited to an interview here (with the picture and video). */
  directions?: string;
  hasImage?: boolean;
  hasVideo?: boolean;
}

export interface Department extends SourceFields {
  id: string;
  name: string;
  parentId: string | null;
  description: string;
}

export interface JobTitle extends SourceFields {
  id: string;
  title: string;
  employees: number;
  active: boolean;
}

export type ScheduleType = "duration" | "clock";
export type Weekday = "Monday" | "Tuesday" | "Wednesday" | "Thursday" | "Friday" | "Saturday" | "Sunday";

export interface ScheduleDay {
  day: Weekday;
  enabled: boolean;
  /** Working minutes (duration-based) or the span between start and end (clock-based). */
  minutes: number;
  start?: string;
  end?: string;
}

export interface WorkSchedule {
  id: string;
  name: string;
  isDefault: boolean;
  active: boolean;
  effectiveFrom: string; // ISO date
  standardMinutesPerDay: number;
  type: ScheduleType;
  days: ScheduleDay[];
}

export type PermissionLevel = "view_edit" | "view" | "none";
export type PermissionScope = "all" | "team" | "self";

export interface Role {
  id: string;
  name: string;
  description: string;
  isDefault: boolean;
  scope: PermissionScope;
  permissions: Record<string, PermissionLevel>;
  memberIds: string[];
}

export type IntegrationCategory = "ats" | "communication" | "calendar" | "payroll";

export interface Integration {
  id: string;
  name: string;
  category: IntegrationCategory;
  tag: string;
  description: string;
  connected: boolean;
  /** Logo colours drawn by `IntegrationLogo`. */
  logo: { bg: string; glyph: string };
}

export type PlanId = "essentials" | "perform" | "engage";
export type BillingCycle = "monthly" | "annual";

export interface Plan {
  id: PlanId;
  name: string;
  tagline: string;
  badge?: { label: string; tone: "success" | "orange" };
  /** UZS (so'm) per employee per month when billed annually. */
  annualMonthlyPrice: number;
  /** UZS (so'm) per employee per month when billed monthly (annual / 0.8). */
  monthlyPrice: number;
  lead?: string;
  features: string[];
  trial: boolean;
}

export interface Subscription {
  id: "current";
  /** "" when the company is on no paid plan yet (a fresh company): the page shows the free-plan state. */
  planId: PlanId | "";
  employees: number;
  price: number;
  cycle: BillingCycle;
}

export type BillingStatus = "UNPAID" | "PAID_OFF" | "NOT_ACTIVE";

export interface BillingRecord {
  id: string;
  plan: string;
  status: BillingStatus;
  cycle: number;
  createdAt: string;
  endsAt: string;
}

export interface NotificationPreference {
  id: string;
  title: string;
  description: string;
  enabled: boolean;
}
