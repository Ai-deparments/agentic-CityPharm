// Typed async payroll services over /api/hr/payroll/* (hrapp/apps/hr/payroll). The server keeps money in minor units
// (tiyin); the UI's types are whole so'm, so every amount is divided by 100 here and multiplied back on the way in.
import { employeeById, type AvatarTint, type EmployeeStatus, type EmploymentType } from "@/data/people";
import { HttpError, get, post } from "@/lib/http";
import { formatDateRange } from "@/lib/format";
import type {
  DateRange,
  EmployeePayrollDetail,
  MoneyItem,
  OvertimeEntry,
  PayrollListParams,
  PayrollRow,
  PayrollSettings,
} from "../data/types";

export class NotFoundError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "NotFoundError";
  }
}

// ---------------------------------------------------------------- wire shapes (what the server sends)
type Id = string | number;

interface ApiEmployee {
  id: number;
  legacyId: string | null;
  name: string;
  email: string;
  department: string;
  jobTitle: string;
  status: string;
  employmentType: string;
  employeeNo: string;
  office: string;
  joinDate: string;
}

interface ApiTotals {
  periods: number;
  salary: number;
  actual: number;
  recurring: number;
  oneOff: number;
  offset: number;
  overtime: number;
  totalComp: number;
}

type ApiRow = ApiEmployee & ApiTotals & { employeeId: number };
type ApiItem = MoneyItem & { period: string };
type ApiOvertime = OvertimeEntry & { period: string };

interface ApiDetail {
  employee: ApiEmployee;
  range: DateRange;
  totals: ApiTotals;
  recurringItems: ApiItem[];
  oneOffItems: ApiItem[];
  offsetItems: ApiItem[];
  overtimeEntries: ApiOvertime[];
  attendance: EmployeePayrollDetail["attendance"];
  carryOverMinutes: number;
  profile: Omit<EmployeePayrollDetail["profile"], "id" | "salaryInForce"> & { id: number; salaryInForce?: number };
}

interface ApiSettings extends Omit<PayrollSettings, "components"> {
  components: (PayrollSettings["components"][number] & { kind: "EARNING" | "DEDUCTION" })[];
}

// ---------------------------------------------------------------- mapping
const TINTS: AvatarTint[] = ["green", "blue", "violet", "orange", "teal", "yellow"];
const som = (minor: number) => Math.round(minor / 100);
const key = (employee: { id: number; legacyId: string | null }) => employee.legacyId ?? String(employee.id);
const tintOf = (employee: { id: number; legacyId: string | null }) => employeeById(employee.id)?.avatarTint ?? TINTS[employee.id % TINTS.length]!;
const statusOf = (status: string) => (status === "ONBOARDING" ? "ON_BOARDING" : status) as EmployeeStatus;
const typeOf = (type: string) => (type.charAt(0) + type.slice(1).toLowerCase()) as EmploymentType;

const totalsOf = (t: ApiTotals) => ({
  periods: t.periods,
  salary: som(t.salary),
  actual: som(t.actual),
  recurring: som(t.recurring),
  oneOff: som(t.oneOff),
  offset: som(t.offset),
  overtime: som(t.overtime),
  totalComp: som(t.totalComp),
});

/** "2023-01-01..2023-01-31" (the server) → the UI's formatted range. */
const periodLabel = (period: string) => {
  const [start = "", end = ""] = period.split("..");
  return start && end ? formatDateRange(start, end) : period;
};
const itemOf = (item: ApiItem) => ({ label: item.label, amount: som(item.amount), period: periodLabel(item.period) });
const overtimeOf = (entry: ApiOvertime) => ({ minutes: entry.minutes, type: entry.type, amount: som(entry.amount), period: periodLabel(entry.period) });

const settingsOf = (raw: ApiSettings): PayrollSettings => ({
  id: "general",
  currency: raw.currency,
  salaryBasis: raw.salaryBasis,
  workingDays: raw.workingDays,
  overtimeMultiplier: raw.overtimeMultiplier,
  overtimeRounding: raw.overtimeRounding,
  // The settings page edits the earning components; deductions (tax, insurance) are not its switches.
  components: raw.components.filter((c) => c.kind === "EARNING").map(({ key: k, label, enabled, taxable }) => ({ key: k, label, enabled, taxable })),
});

// ---------------------------------------------------------------- calls
export async function listPayroll(params: PayrollListParams): Promise<PayrollRow[]> {
  const { items } = await get<{ items: ApiRow[] }>("payroll", { from: params.from, to: params.to, query: params.query?.trim(), department: params.department });
  return items.map((row) => ({
    id: key(row),
    employeeId: key(row),
    employeeNo: row.employeeNo,
    name: row.name,
    email: row.email,
    avatarTint: tintOf(row),
    department: row.department,
    ...totalsOf(row),
  }));
}

export async function getEmployeePayroll(employeeId: Id, range: DateRange): Promise<EmployeePayrollDetail> {
  let raw: ApiDetail;
  try {
    raw = await get<ApiDetail>(`payroll/employees/${encodeURIComponent(String(employeeId))}`, { from: range.from, to: range.to });
  } catch (error) {
    if (error instanceof HttpError && error.status === 404) throw new NotFoundError(`Employee ${employeeId} not found`);
    throw error;
  }
  const { employee } = raw;
  return {
    employee: {
      id: key(employee),
      employeeNo: employee.employeeNo,
      name: employee.name,
      email: employee.email,
      jobTitle: employee.jobTitle,
      department: employee.department,
      office: employee.office,
      status: statusOf(employee.status),
      employmentType: typeOf(employee.employmentType),
      joinDate: employee.joinDate,
      avatarTint: tintOf(employee),
    },
    range,
    totals: totalsOf(raw.totals),
    recurringItems: raw.recurringItems.map(itemOf),
    oneOffItems: raw.oneOffItems.map(itemOf),
    offsetItems: raw.offsetItems.map(itemOf),
    overtimeEntries: raw.overtimeEntries.map(overtimeOf),
    attendance: raw.attendance,
    carryOverMinutes: raw.carryOverMinutes,
    profile: {
      id: key(employee),
      bank: raw.profile.bank,
      dependents: raw.profile.dependents,
      lastWorkingDate: raw.profile.lastWorkingDate,
      salaryInForce: raw.profile.salaryInForce ?? null,
    },
  };
}

export async function getPayrollSettings(): Promise<PayrollSettings> {
  return settingsOf(await get<ApiSettings>("payroll/settings"));
}

export async function updatePayrollSettings(patch: Partial<Omit<PayrollSettings, "id">>): Promise<PayrollSettings> {
  return settingsOf(await post<ApiSettings>("payroll/settings", patch));
}


/** The rows chosen on the list, as the page turns them into a CSV (api/export.ts). They were read under the caller's
 * permission and scope; the server's own export is GET /api/hr/payroll/export. */
export async function requestPayrollExport(rows: readonly PayrollRow[]): Promise<readonly PayrollRow[]> {
  return rows;
}
