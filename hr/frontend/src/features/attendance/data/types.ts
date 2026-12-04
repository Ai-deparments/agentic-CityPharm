import type { AvatarTint } from "@/data/people";
import { timezoneLabel as brandTimezoneLabel } from "@/lib/brand";

// Attendance domain types (mock). Durations are integer minutes; dates are ISO `yyyy-MM-dd`; clock times are "HH:mm".

export type RecordKind = "ON_TIME" | "LATE" | "ABSENT";
export type RecordStatus = "PENDING" | "APPROVED" | "REJECTED";

/** Enum values in display order; labels come from `tEnum("attendance.kind" | "attendance.status", value)`. */
export const RECORD_KINDS: RecordKind[] = ["ON_TIME", "LATE", "ABSENT"];
export const RECORD_STATUSES: RecordStatus[] = ["PENDING", "APPROVED", "REJECTED"];

/** "(GMT+5)": the company's clock (its brand timezone), which the attendance times are on. */
export const timezoneLabel = (): string => brandTimezoneLabel();

export interface ClockSession {
  clockIn: string;
  clockInLocation: string;
  clockOut: string | null;
  clockOutLocation: string | null;
  /** The selfie of the mark (the Mini App, owner 21.11): an /api/hr/attendance/photos/… address, or null. */
  clockInPhoto?: string | null;
  clockOutPhoto?: string | null;
}

export interface AttendanceRecord {
  id: string;
  employeeId: string;
  date: string;
  kind: RecordKind;
  /** First clock-in / last clock-out of the day (null when absent or still clocked in). */
  clockIn: string | null;
  clockInLocation: string | null;
  clockOut: string | null;
  clockOutLocation: string | null;
  /** Individual clock sessions (more than one = split shift, shown through the row expander). */
  sessions: ClockSession[];
  workScheduleMin: number;
  loggedMin: number;
  paidMin: number;
  overtimeMin: number;
  status: RecordStatus;
  note: string | null;
  /** The day's first check-in selfie and last check-out selfie, when they were taken. */
  clockInPhoto?: string | null;
  clockOutPhoto?: string | null;
}

export interface AttendanceSummary {
  workScheduleMin: number;
  loggedMin: number;
  paidMin: number;
  overtimeMin: number;
}

export interface EmployeeAttendanceRow {
  id: string;
  employeeId: string;
  /** The person's directory fields, sent with the row by the server. */
  name: string;
  email: string;
  employmentType: string;
  avatarTint: AvatarTint;
  /** Average paid minutes per worked day in the range (reference "6h/8h"). */
  paidMin: number;
  workScheduleMin: number;
  /** Total overtime in the range. */
  overtimeMin: number;
  /** APPROVED when every record in the range is approved; PENDING when some are waiting; null = no records. */
  status: RecordStatus | null;
  /** Paid minutes on the day column's date (the "11 Apr" column). */
  dayMin: number;
  recordCount: number;
}

export interface ClockState {
  /** ISO datetime of the open clock-in, or null when checked out. */
  checkedInAt: string | null;
  location: string;
}

export type HoursCalculation = "EVERY_VALID" | "FIRST_LAST";
export type CycleUnit = "WEEKLY" | "MONTHLY";
export type QrUnit = "SECOND" | "MINUTE" | "HOUR";
export type QrSecurity = "PUBLIC_URL" | "SIGNED_IN" | "OFFICE_NETWORK";

export interface AttendanceSettings {
  id: string;
  hoursCalculation: HoursCalculation;
  startDate: string;
  cycleEvery: number;
  cycleUnit: CycleUnit;
  repeatOn: string;
  location: string;
  qrEvery: number;
  qrUnit: QrUnit;
  qrSecurity: QrSecurity;
  /** «Keldim» / «Ketdim» in the Mini App need a selfie (on by default). */
  photoRequired?: boolean;
}

// ---- «Smena»: who is at work now (GET attendance/shift, hrapp/apps/hr/attendance/shift.py) ----
export type ShiftActionKind = "check_in" | "check_out" | "auto_closed" | "lesson_started" | "test_started" | "lesson_finished" | "bot_message" | "chat_message";

export interface ShiftAction {
  kind: ShiftActionKind;
  at: string;
  time: string;
  title?: string;
  score?: number | null;
  passed?: boolean | null;
  place?: string;
}

export interface ShiftPerson {
  id: number;
  name: string;
  job: string;
  status: "on" | "left";
  workday: boolean;
  /** «09:00–18:00»: the person's own schedule (or the settings' default). */
  schedule: string;
  since: string;
  sinceAt: string;
  out: string | null;
  lateMin: number;
  workedMin: number;
  autoClosed: boolean;
  place: { where: "inside" | "outside" | "unchecked"; name: string; distanceM: number | null; radiusM: number | null };
  photo: string | null;
  outPhoto: string | null;
  lastAction: ShiftAction | null;
}

/** `notYet` = «Kelmagan» (a working day, no mark, no approved leave); `leave` = on an approved leave today. */
export interface ShiftTotals { on: number; left: number; late: number; outside: number; notYet: number; leave: number }

export interface ShiftAbsent { id: number; name: string; job: string; schedule: string; overdueMin: number }
export interface ShiftOnLeave { id: number; name: string; job: string; type: string; color: string; from: string; to: string }
export interface ShiftFeedItem {
  id: number; name: string; job: string; office: string;
  kind: "check_in" | "check_out" | "auto_closed"; at: string; time: string; lateMin?: number;
}

export interface ShiftBoard {
  date: string;
  now: string;
  timezone: string;
  officeNames: string[];
  offices: { name: string; people: ShiftPerson[]; absent: ShiftAbsent[]; onLeave: ShiftOnLeave[]; totals: ShiftTotals }[];
  totals: ShiftTotals;
  /** The day's marks, newest first («Kun lentasi»). */
  feed: ShiftFeedItem[];
  /** Sales by seller: not available from the company's sales system yet (the page says why). */
  sales: { available: boolean; reason: string };
}

export type ClockDevice = "DESKTOP" | "MOBILE";
export type LocationPolicy = "DENY_OUTSIDE" | "ALLOW_WITH_NOTE" | "ALLOW_ANYWHERE";

export interface AttendanceLocation {
  id: string;
  name: string;
  devices: ClockDevice[];
  qrCode: boolean;
  geofencing: boolean;
  address: string;
  radiusKm: number;
  policy: LocationPolicy;
  /** The branch's point: the HR bot's Mini App accepts «Keldim» only within radiusKm of it (geofencing on). */
  latitude?: number | null;
  longitude?: number | null;
}

/** Enum values in display order; labels come from `tEnum("attendance.policy" | "attendance.device", value)`. */
export const LOCATION_POLICIES: LocationPolicy[] = ["DENY_OUTSIDE", "ALLOW_WITH_NOTE", "ALLOW_ANYWHERE"];
export const CLOCK_DEVICES: ClockDevice[] = ["DESKTOP", "MOBILE"];

export interface QrCode {
  token: string;
  generatedAt: string;
  expiresAt: string;
}
