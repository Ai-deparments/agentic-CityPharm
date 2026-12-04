// Typed services for the Time Off module over the platform's HR API (/api/hr/time-off/*, docs/integration/CONTRACTS.md §4).
// The server decides scope and permissions; ids come back as numbers with the former mock id as `legacyId`, and the UI
// keeps the ids it already compares (`emp-001`, `lt-annual`) wherever a legacy id exists.
import { get, idempotencyKey, post } from "@/lib/http";
import type {
  BalanceEvent,
  DateRange,
  Holiday,
  LeaveBalance,
  LeavePolicy,
  LeaveType,
  RequestStatus,
  TimeOffRequest,
} from "../data/types";

const BASE = "time-off";

interface Listed<T> {
  items: T[];
}

/** What the server sends: every id may be a number, and rows seeded from the mocks carry `legacyId`. */
type Wire<T> = Omit<T, "id" | "employeeId" | "typeId" | "assigneeId" | "changedById"> & {
  id: number | string;
  legacyId?: string | null;
  employeeId?: number | string;
  typeId?: number | string;
  assigneeId?: number | string | null;
  changedById?: number | string | null;
  periodYear?: number;
};

const ref = (value: number | string | null | undefined): string => (value === null || value === undefined ? "" : String(value));
const optionalRef = (value: number | string | null | undefined): string | null => (value === null || value === undefined ? null : String(value));
/** Types, policies and holidays are addressed by either id; the mock id is kept so seeded deep links stay valid. */
const settingId = (row: { id: number | string; legacyId?: string | null }): string => row.legacyId ?? String(row.id);

const toRequest = (row: Wire<TimeOffRequest>): TimeOffRequest => ({
  id: String(row.id),
  employeeId: ref(row.employeeId),
  employeeName: row.employeeName ?? "",
  typeId: ref(row.typeId),
  from: row.from,
  to: row.to,
  totalDays: row.totalDays,
  attachmentName: row.attachmentName ?? null,
  status: row.status,
  note: row.note ?? "",
  assigneeId: optionalRef(row.assigneeId),
  createdAt: row.createdAt,
  source: row.source,
  locked: row.locked,
  odooArchived: row.odooArchived,
});

const toBalance = (row: Wire<LeaveBalance>): LeaveBalance => ({
  id: String(row.id),
  employeeId: ref(row.employeeId),
  typeId: ref(row.typeId),
  days: row.days,
  description: row.description ?? "",
});

const toBalanceEvent = (row: Wire<BalanceEvent>): BalanceEvent => ({
  id: String(row.id),
  employeeId: ref(row.employeeId),
  date: row.date,
  event: row.event,
  typeId: ref(row.typeId),
  changedByName: row.changedByName,
  changedById: optionalRef(row.changedById),
  changeDays: row.changeDays,
});

const toHoliday = (row: Wire<Holiday>): Holiday => ({ id: settingId(row), name: row.name, from: row.from, to: row.to });

const toLeaveType = (row: Wire<LeaveType>): LeaveType => ({
  id: settingId(row),
  name: row.name,
  paid: row.paid,
  unit: row.unit,
  enabled: row.enabled,
  source: row.source,
  locked: row.locked,
  odooArchived: row.odooArchived,
});

const toPolicy = (row: Wire<LeavePolicy>): LeavePolicy => ({
  id: settingId(row),
  name: row.name,
  typeId: ref(row.typeId),
  description: row.description ?? "",
  eligibility: row.eligibility ?? "",
  assignDate: row.assignDate,
  accrualFrequency: row.accrualFrequency,
  entitlement: row.entitlement,
  maxCarryOver: row.maxCarryOver,
  carryOverMonth: row.carryOverMonth,
  carryOverDay: row.carryOverDay,
  durationAllowed: row.durationAllowed,
});

// Requests -----------------------------------------------------------------

export type RequestScope = "my" | "team" | "all";

export interface RequestFilters {
  scope: RequestScope;
  range?: DateRange | null;
  typeId?: string;
  status?: RequestStatus | "";
  search?: string;
}

export async function listRequests(filters: RequestFilters): Promise<TimeOffRequest[]> {
  const body = await get<Listed<Wire<TimeOffRequest>>>(`${BASE}/requests`, {
    scope: filters.scope,
    from: filters.range?.from,
    to: filters.range?.to,
    typeId: filters.typeId,
    status: filters.status,
    q: filters.search?.trim(),
  });
  return body.items.map(toRequest);
}

export interface RequestInput {
  typeId: string;
  from: string;
  to: string;
  note: string;
  attachmentName: string | null;
  assigneeId: string | null;
  /** HR enters someone's leave itself («Taʼtil qoʻshish»): with `employeeId`, made already approved (server: `.edit`). */
  employeeId?: string;
  approveNow?: boolean;
}

/** Without `employeeId` the request is the signed-in person's own (the server knows who that is). */
export async function createRequest(input: RequestInput, employeeId?: string): Promise<TimeOffRequest> {
  const body = employeeId ? { ...input, employeeId } : input;
  return toRequest(await post<Wire<TimeOffRequest>>(`${BASE}/requests/create`, body, { idempotencyKey: idempotencyKey() }));
}

export async function updateRequest(id: string, input: Partial<RequestInput>): Promise<TimeOffRequest> {
  return toRequest(await post<Wire<TimeOffRequest>>(`${BASE}/requests/${id}/update`, input));
}

/** The server needs a reason for a rejection; the current drawers have no field for one, so a neutral text is sent. */
const NO_REASON = "Sabab koʻrsatilmagan";
const DECISION: Record<Exclude<RequestStatus, "PENDING">, string> = { APPROVED: "approve", REJECTED: "reject", CANCELLED: "cancel" };

const decisionBody = (status: RequestStatus, reason?: string) => (status === "REJECTED" ? { reason: reason?.trim() || NO_REASON } : reason ? { reason } : {});

export async function setRequestStatus(id: string, status: RequestStatus, reason?: string): Promise<TimeOffRequest> {
  if (status === "PENDING") throw new Error("REQUEST_CANNOT_REOPEN");
  return toRequest(await post<Wire<TimeOffRequest>>(`${BASE}/requests/${id}/${DECISION[status]}`, decisionBody(status, reason)));
}

export async function setRequestsStatus(ids: readonly string[], status: RequestStatus, reason?: string): Promise<TimeOffRequest[]> {
  if (status === "PENDING") throw new Error("REQUEST_CANNOT_REOPEN");
  if (status === "CANCELLED") return Promise.all(ids.map((id) => setRequestStatus(id, status, reason)));
  const path = status === "APPROVED" ? "bulk-approve" : "bulk-reject";
  const body = await post<{ updated: Wire<TimeOffRequest>[] }>(`${BASE}/requests/${path}`, { ids: ids.map(Number), ...decisionBody(status, reason) });
  return body.updated.map(toRequest);
}

export async function deleteRequest(id: string): Promise<void> {
  await post(`${BASE}/requests/${id}/delete`);
}

// Balances -----------------------------------------------------------------

/** One card per leave type: the newest year the ledger has for it. Without `employeeId`, the signed-in person's own. */
export async function listBalances(employeeId?: string): Promise<LeaveBalance[]> {
  const body = await get<Listed<Wire<LeaveBalance>>>(`${BASE}/balances`, { employeeId });
  const newest = new Map<string, Wire<LeaveBalance>>();
  for (const row of body.items) {
    const key = ref(row.typeId);
    const kept = newest.get(key);
    if (!kept || (row.periodYear ?? 0) > (kept.periodYear ?? 0)) newest.set(key, row);
  }
  return [...newest.values()].map(toBalance);
}

export interface BalanceHistoryFilters {
  employeeId?: string;
  range?: DateRange | null;
  typeId?: string;
}

export async function listBalanceHistory(filters: BalanceHistoryFilters = {}): Promise<BalanceEvent[]> {
  const body = await get<Listed<Wire<BalanceEvent>>>(`${BASE}/balance-events`, {
    employeeId: filters.employeeId,
    from: filters.range?.from,
    to: filters.range?.to,
    typeId: filters.typeId,
  });
  return body.items.map(toBalanceEvent).sort((a, b) => b.date.localeCompare(a.date));
}

// Holidays -----------------------------------------------------------------

export type HolidayInput = Omit<Holiday, "id">;

export const listHolidays = (): Promise<Holiday[]> =>
  get<Listed<Wire<Holiday>>>(`${BASE}/holidays`).then((body) => body.items.map(toHoliday).sort((a, b) => a.from.localeCompare(b.from)));
export const createHoliday = (input: HolidayInput): Promise<Holiday> => post<Wire<Holiday>>(`${BASE}/holidays/create`, input).then(toHoliday);
export const updateHoliday = (id: string, input: Partial<HolidayInput>): Promise<Holiday> =>
  post<Wire<Holiday>>(`${BASE}/holidays/${encodeURIComponent(id)}/update`, input).then(toHoliday);
export const deleteHoliday = async (id: string): Promise<void> => {
  await post(`${BASE}/holidays/${encodeURIComponent(id)}/delete`);
};

// Types & policies ---------------------------------------------------------

export type LeaveTypeInput = Omit<LeaveType, "id">;
export type LeavePolicyInput = Omit<LeavePolicy, "id">;

export const listLeaveTypes = (): Promise<LeaveType[]> => get<Listed<Wire<LeaveType>>>(`${BASE}/types`).then((body) => body.items.map(toLeaveType));
export const createLeaveType = (input: LeaveTypeInput): Promise<LeaveType> => post<Wire<LeaveType>>(`${BASE}/types/create`, input).then(toLeaveType);
export const updateLeaveType = (id: string, input: Partial<LeaveTypeInput>): Promise<LeaveType> =>
  post<Wire<LeaveType>>(`${BASE}/types/${encodeURIComponent(id)}/update`, input).then(toLeaveType);

/** The server removes the type's policies with it. */
export async function deleteLeaveType(id: string): Promise<void> {
  await post(`${BASE}/types/${encodeURIComponent(id)}/delete`);
}

export const listPolicies = (): Promise<LeavePolicy[]> => get<Listed<Wire<LeavePolicy>>>(`${BASE}/policies`).then((body) => body.items.map(toPolicy));
export const createPolicy = (input: LeavePolicyInput): Promise<LeavePolicy> => post<Wire<LeavePolicy>>(`${BASE}/policies/create`, input).then(toPolicy);
export const updatePolicy = (id: string, input: Partial<LeavePolicyInput>): Promise<LeavePolicy> =>
  post<Wire<LeavePolicy>>(`${BASE}/policies/${encodeURIComponent(id)}/update`, input).then(toPolicy);
export const deletePolicy = async (id: string): Promise<void> => {
  await post(`${BASE}/policies/${encodeURIComponent(id)}/delete`);
};
