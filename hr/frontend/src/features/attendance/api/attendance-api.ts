// The attendance module's calls to the platform (/api/hr/attendance/*, hrapp/apps/hr/attendance). Function names and
// return shapes are the ones the components already use; ids arrive as numbers and are handed on as strings, and an
// employee is named by the id the people list knows (`employeeId`: the server id, or a former mock id such as "emp-001").
// Who "me" is, which employees a caller sees, and every permission are decided by the server, never here.
import { get, post } from "@/lib/http";
import type {
  AttendanceLocation,
  AttendanceRecord,
  AttendanceSettings,
  AttendanceSummary,
  ClockState,
  EmployeeAttendanceRow,
  QrCode,
  RecordKind,
  RecordStatus,
  ShiftBoard,
} from "../data/types";

const BASE = "attendance";

type Id = string | number;
type FromServer<T> = Omit<T, "id"> & { id: Id };
interface Items<T> {
  items: T[];
}

/** Server ids are numbers; the components keep comparing and keying by strings. */
const withStringId = <T extends { id: string }>(row: FromServer<T>): T => ({ ...row, id: String(row.id) }) as T;

export interface RecordFilters {
  from: string;
  to: string;
  kind?: RecordKind | "";
  location?: string;
  status?: RecordStatus | "";
}

export interface MyAttendanceParams extends RecordFilters {
  employeeId: string;
}

const filterQuery = (filters: RecordFilters) => ({ from: filters.from, to: filters.to, kind: filters.kind, location: filters.location, status: filters.status });

async function listRecords(employee: string, filters: RecordFilters): Promise<AttendanceRecord[]> {
  const body = await get<Items<FromServer<AttendanceRecord>>>(`${BASE}/records`, { employee, ...filterQuery(filters) });
  return body.items.map(withStringId);
}

/** My Attendance rows for the selected range, newest first. Always the signed-in person's own: the server reads who
 * that is from the session, so `employeeId` (the signed-in person's id, a cache key) is not sent. */
export async function listMyAttendance(params: MyAttendanceParams): Promise<AttendanceRecord[]> {
  return listRecords("me", params);
}

/** Stat cards: the signed-in person's totals for the last 7 days (as above, the server decides who "me" is). */
export async function getWeeklySummary(_employeeId: string): Promise<AttendanceSummary> {
  return get<AttendanceSummary>(`${BASE}/summary`, { employee: "me" });
}

export interface EmployeeAttendanceParams extends RecordFilters {
  scope: "team" | "all";
  /** The single day shown in the day column ("11 Apr"). */
  day: string;
}

/** One summary row per employee for Team / Employee Attendance (only the employees the caller's scope shows). */
export async function listEmployeeAttendance(params: EmployeeAttendanceParams): Promise<EmployeeAttendanceRow[]> {
  const body = await get<Items<FromServer<EmployeeAttendanceRow>>>(`${BASE}/employees`, { scope: params.scope, day: params.day, ...filterQuery(params) });
  return body.items.map(withStringId);
}

/** Records of one employee in a range (detail drawer from the row menu). */
export async function listEmployeeRecords(employeeId: string, filters: RecordFilters): Promise<AttendanceRecord[]> {
  return listRecords(employeeId, filters);
}

/** Approves every pending record of an employee inside the range. Returns the number of records approved. */
export async function approveEmployeeRecords(employeeId: string, filters: RecordFilters): Promise<number> {
  const body = await post<{ approved: number }>(`${BASE}/employees/${encodeURIComponent(employeeId)}/approve`, { from: filters.from, to: filters.to });
  return body.approved;
}

export interface PaidTimeInput {
  paidMin: number;
  note: string;
}

/** Edit Paid Time modal: stores the new paid time and note and sends the record back to approval. */
export async function updatePaidTime(id: string, input: PaidTimeInput): Promise<AttendanceRecord> {
  return withStringId(await post<FromServer<AttendanceRecord>>(`${BASE}/records/${encodeURIComponent(id)}/paid-time`, { paidMin: input.paidMin, note: input.note.trim() }));
}

export async function getClockState(): Promise<ClockState> {
  return get<ClockState>(`${BASE}/clock`);
}

/** Opens the signed-in person's session; the server refuses a second one (409 `state`). */
export async function clockIn(location: string): Promise<ClockState> {
  return post<ClockState>(`${BASE}/clock/in`, { location });
}

export interface ClockOutInput {
  employeeId: string;
  note: string;
}

/** Closes the open session and writes (or extends) today's record. Always one's own: `employeeId` is not sent. */
export async function clockOut(input: ClockOutInput): Promise<{ state: ClockState; record: AttendanceRecord }> {
  const body = await post<{ state: ClockState; record: FromServer<AttendanceRecord> }>(`${BASE}/clock/out`, { note: input.note.trim() });
  return { state: body.state, record: withStringId(body.record) };
}

export async function getSettings(): Promise<AttendanceSettings> {
  return withStringId(await get<FromServer<AttendanceSettings>>(`${BASE}/settings`));
}

export async function updateSettings(patch: Partial<Omit<AttendanceSettings, "id">>): Promise<AttendanceSettings> {
  return withStringId(await post<FromServer<AttendanceSettings>>(`${BASE}/settings`, patch));
}

export async function listLocations(): Promise<AttendanceLocation[]> {
  const body = await get<Items<FromServer<AttendanceLocation>>>(`${BASE}/locations`);
  return body.items.map(withStringId);
}

export async function createLocation(input: Omit<AttendanceLocation, "id">): Promise<AttendanceLocation> {
  return withStringId(await post<FromServer<AttendanceLocation>>(`${BASE}/locations`, input));
}

export async function updateLocation(id: string, patch: Partial<Omit<AttendanceLocation, "id">>): Promise<AttendanceLocation> {
  return withStringId(await post<FromServer<AttendanceLocation>>(`${BASE}/locations/${encodeURIComponent(id)}`, patch));
}

export async function removeLocation(id: string): Promise<void> {
  await post<{ ok: boolean }>(`${BASE}/locations/${encodeURIComponent(id)}/remove`);
}

/** Asks the server for a one-time QR token that expires after the interval (it keeps only the token's hash). */
export async function generateQrCode(input: Pick<AttendanceSettings, "qrEvery" | "qrUnit">): Promise<QrCode> {
  return post<QrCode>(`${BASE}/qr`, { qrEvery: input.qrEvery, qrUnit: input.qrUnit });
}

/** «Smena»: who is at work now, by branch (within the caller's scope). */
export async function getShift(office: string): Promise<ShiftBoard> {
  return get<ShiftBoard>(`${BASE}/shift${office ? `?office=${encodeURIComponent(office)}` : ""}`);
}
