// Time Off domain types (Agent 08). Dates are ISO `yyyy-MM-dd`; money/durations are integers.
import type { BadgeTone } from "@/components/ui/badge";

export type RequestStatus = "APPROVED" | "PENDING" | "REJECTED" | "CANCELLED";

/** Display labels come from the dictionary: `tEnum("time-off.status", status)`. */
export const REQUEST_STATUS_TONE: Record<RequestStatus, BadgeTone> = {
  APPROVED: "success",
  PENDING: "warn",
  REJECTED: "danger",
  CANCELLED: "neutral",
};

export const REQUEST_STATUSES: readonly RequestStatus[] = ["APPROVED", "PENDING", "REJECTED", "CANCELLED"];

export type DurationMode = "single" | "multiple";

export interface DateRange {
  from: string;
  to: string;
}

export interface TimeOffRequest {
  id: string;
  employeeId: string;
  /** The person's name as the server sends it with the request. */
  employeeName: string;
  typeId: string;
  from: string;
  to: string;
  /** Inclusive calendar days between `from` and `to`. */
  totalDays: number;
  attachmentName: string | null;
  status: RequestStatus;
  note: string;
  /** Colleague who covers while away ("Assign To"). */
  assigneeId: string | null;
  createdAt: string;
  /** From Odoo (decided there: 02.12) or made here. */
  source?: "odoo" | "manual";
  locked?: string[];
  odooArchived?: boolean;
}

export interface LeaveBalance {
  id: string;
  employeeId: string;
  typeId: string;
  days: number;
  description: string;
}

export interface BalanceEvent {
  id: string;
  employeeId: string;
  date: string;
  event: "Take Time Off" | "Accrual" | "Carry Over" | "Adjustment";
  typeId: string;
  changedByName: string;
  /** Employee id when a person made the change; null for the office / system. */
  changedById: string | null;
  changeDays: number;
}

export interface Holiday {
  id: string;
  name: string;
  from: string;
  to: string;
}

export type LeaveUnit = "days" | "hours";

export interface LeaveType {
  id: string;
  name: string;
  paid: boolean;
  unit: LeaveUnit;
  enabled: boolean;
  source?: "odoo" | "manual";
  locked?: string[];
  odooArchived?: boolean;
}

export type AssignDate = "Upon join date" | "After probation" | "Start of the year";
export type AccrualFrequency = "Yearly" | "Monthly";
export type DurationAllowed = "hourly" | "half_day" | "full_day";

export const ASSIGN_DATES: readonly AssignDate[] = ["Upon join date", "After probation", "Start of the year"];
export const ACCRUAL_FREQUENCIES: readonly AccrualFrequency[] = ["Yearly", "Monthly"];
/** Enum literals for carry-over month; displayed via `tEnum("time-off.month", m)`. */
export const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] as const;

export const DURATION_ALLOWED: readonly DurationAllowed[] = ["hourly", "half_day", "full_day"];

export interface LeavePolicy {
  id: string;
  name: string;
  typeId: string;
  description: string;
  eligibility: string;
  assignDate: AssignDate;
  accrualFrequency: AccrualFrequency;
  /** Days per year. */
  entitlement: number;
  maxCarryOver: number;
  carryOverMonth: (typeof MONTHS)[number];
  carryOverDay: number;
  durationAllowed: DurationAllowed;
}
