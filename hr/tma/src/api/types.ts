// The contract of /api/hr/tma/* (hrapp/apps/hr/attendance/tma.py). Identity: every call carries
// `Authorization: tma <initDataRaw>` (verified on the server with the bot's HMAC); on the local stand only, with
// HR_TMA_DEV=1 on the server, `X-Tma-Dev: <telegramId>` instead. Times "HH:mm" are the company's clock; iso strings are
// server instants. Errors: {error: string (Uzbek, shown as is), code: string, ...extra}.

export type Role = "employee" | "hr";

export interface Me {
  employee: { id: number; name: string; office: string; job: string };
  role: Role;
  company: string;
  webSheetUrl: string | null;          // the web payroll sheet (HR only)
  now: string;                         // server instant
  timezone: string;
}

export interface SessionPart {
  id: number;
  in: string;
  out: string | null;
  autoClosed: boolean;
  place: string;
  photoIn: boolean;                    // a selfie was taken at «Keldim» (GET photo/<id>/in)
  photoOut: boolean;                   // … at «Ketdim»
}

export interface Today {
  date: string;                        // yyyy-MM-dd
  workday: boolean;
  photoRequired: boolean;              // «Keldim» / «Ketdim» need a selfie (Davomat settings, on by default)
  schedule: { start: string; end: string; source: "schedule" | "settings" };
  state: "not_in" | "in" | "out";
  checkedInAt: string | null;          // iso, first check-in of the day
  checkedOutAt: string | null;         // iso, last check-out (when state = out)
  workedMin: number;                   // closed sessions + the open one until now
  lateMin: number | null;              // minutes after schedule.start of the first check-in (0 = on time; null = not in)
  sessions: SessionPart[];
  geofence: { required: boolean; branch: string | null; radiusM: number | null };
}

export interface CheckBody { lat?: number; lon?: number; accuracy?: number; photo?: string /* data:image/jpeg;base64,… */ }

export type DayKind = "ON_TIME" | "LATE" | "ABSENT" | "ON_LEAVE" | "HOLIDAY" | "OFF" | "FUTURE" | "TODAY" | "NONE";
export type CorrectionStatus = "PENDING" | "APPROVED" | "REJECTED";

export interface Day {
  date: string;
  weekday: number;                     // ISO 1..7
  kind: DayKind;
  in: string | null;
  out: string | null;
  workedMin: number;
  lateMin: number | null;
  autoClosed: boolean;
  correction: CorrectionStatus | null;
}

export interface Month {
  month: string;                       // yyyy-MM
  label: string;                       // "Noyabr 2026"
  employee: { id: number; name: string; office: string; job: string };
  days: Day[];
  summary: { workdays: number; came: number; late: number; lateMin: number; absent: number; autoClosed: number };
  // the same numbers as the payroll sheet's row (payroll/sheet.py build_inputs + compute), so'm
  sheet: { status: "OPEN" | "CLOSED"; oklad: number; ishKuni: number; kelmagan: number; ushlanma: number; okladDavomat: number } | null;
}

export interface Correction {
  id: number;
  date: string;
  kind: "FORGOT_IN" | "FORGOT_OUT" | "OTHER";
  clockIn: string | null;              // "HH:mm" asked
  clockOut: string | null;
  reason: string;
  status: CorrectionStatus;
  createdAt: string;
  decidedAt: string | null;
  decidedBy: string | null;
  decisionNote: string | null;
  employee: { id: number; name: string; office: string };
}

export interface LeaveItem { id: number; type: string; from: string; to: string; days: number | null; status: string }

export interface Requests { corrections: Correction[]; leave: LeaveItem[] }

export interface CorrectionBody { date: string; clockIn?: string; clockOut?: string; reason: string }

export type BoardStatus = "came" | "late" | "not_yet" | "left" | "off" | "leave";

export interface BoardPerson {
  id: number; name: string; job: string; status: BoardStatus;
  in: string | null; out: string | null; lateMin: number | null; workedMin: number; autoClosed: boolean;
}

export interface BoardTotals { all: number; came: number; late: number; notYet: number; left: number; off: number }

export interface Board {
  date: string;
  totals: BoardTotals;
  offices: { name: string; totals: BoardTotals; people: BoardPerson[] }[];
  officeNames: string[];
  pendingCorrections: number;
}

// ------------------------------------------------------------------ leave (time_off/tma.py, 03.12)
export type LeaveStatus = "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";

export interface LeaveTypeOption { id: number; name: string; color: string; paid: boolean }

export interface LeaveBalance { typeId: number; type: string; color: string; days: number; entitled: number; used: number; pending: number }

export interface LeaveRequest {
  id: number; typeId: number; type: string; color: string; from: string; to: string; days: number;
  status: LeaveStatus; note: string; decisionComment: string; createdAt: string | null; canCancel: boolean;
}

export interface HrLeaveRequest extends LeaveRequest { employeeId: number; employee: string; job: string; office: string }

export interface LeaveData { types: LeaveTypeOption[]; balances: LeaveBalance[]; requests: LeaveRequest[]; today: string }

export interface LeaveBody { typeId: number; from: string; to: string; note?: string }

/** Where a task came from: a hire, a dismissal, a probation, HR's own (manual) or an HR agent. */
export type TaskSource = "onboarding" | "offboarding" | "probation" | "manual" | "agent";

/** One's own task (documents/vazifalar.py task_row; only the fields the Mini App reads). */
export interface Task {
  id: number; name: string; description: string; dueDate: string | null; completed: boolean; completedAt: string | null;
  source: TaskSource; aboutName: string; assigneeName: string; overdue: boolean; createdBy: string; createdByAgent: string;
}

export interface Tasks { open: Task[]; done: Task[] }

// Endpoints (base /api/hr/tma):
//   GET  me                         → Me
//   GET  today                      → Today
//   POST checkin  CheckBody         → Today   (409 already_in · 403 outside {distanceM, radiusM} · 400 location_required · 400 accuracy)
//   POST checkout CheckBody         → Today   (409 not_in · 403 outside)
//        both: 400 photo_required (no selfie while the settings ask for one) · 400 photo_invalid · 413 photo_too_big
//   GET  photo/<sessionId>/<in|out>  → image/jpeg (own marks; HR: within their scope)
//   GET  month?month=yyyy-MM        → Month   (own)
//   GET  requests                   → Requests
//   POST corrections CorrectionBody → Correction   (409 duplicate pending for the day · 400 validation)
//   HR only (403 {code:"forbidden"} for an employee):
//   GET  hr/today?office=<name>     → Board
//   GET  hr/month?employee=<id>&month=yyyy-MM → Month
//   GET  hr/corrections?status=PENDING|ALL    → {items: Correction[]}
//   POST hr/corrections/<id>/approve {note?}  → Correction
//   POST hr/corrections/<id>/reject  {note}   → Correction
//   GET  leave                       → LeaveData (own)       POST leave LeaveBody → {request}   (409 overlap · 400)
//   POST leave/<id>/cancel           → {request}            (own only; someone else's: 404)
//   GET  hr/leave?status=PENDING|ALL → {items: HrLeaveRequest[]}   (403 without hr.time_off.edit)
//   POST hr/leave/<id>/approve {note?} | reject {note} → {request}
//   GET  tasks                       → Tasks (own: open + done in the last 30 days)
//   POST tasks/<id>/done             → Task                 (own only; someone else's: 404)
