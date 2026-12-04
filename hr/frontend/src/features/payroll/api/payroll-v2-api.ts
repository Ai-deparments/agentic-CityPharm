// Typed calls for the payroll v2 endpoints (/api/hr/payroll/periods, archive, corrections, adjustments, advances, rules,
// sales, finance-mcp). Amounts stay in minor units (tiyin) both ways; the components convert for display and input.
import { get, post, upload } from "@/lib/http";
import type {
  AdjustmentInput,
  AdjustmentListParams,
  AdjustmentType,
  AdjustmentTypeInput,
  AdjustmentV2,
  AdvanceInput,
  AdvanceListParams,
  AdvanceUpdate,
  AdvanceV2,
  ArchiveDetail,
  ArchivePeriod,
  CorrectionInput,
  FinanceMcpState,
  FinanceMcpTokenAnswer,
  FinanceMcpTokenRequest,
  PayrollEmployeeOption,
  PayrollRole,
  PayrollRules,
  PayrollRulesUpdate,
  PeriodAction,
  PeriodSummary,
  PeriodV2,
  SalesFigure,
  SalesImportAnswer,
  SalesImportRequest,
} from "../data/types-v2";

const ref = (id: number | string) => encodeURIComponent(String(id));

// ---------------------------------------------------------------- periods
export async function listPeriodsV2(): Promise<PeriodV2[]> {
  const { items } = await get<{ items: PeriodV2[] }>("payroll/periods");
  return [...items].sort((a, b) => b.periodStart.localeCompare(a.periodStart));
}

export function createPeriodV2(input: { periodStart: string; payDate?: string }): Promise<PeriodV2> {
  return post<PeriodV2>("payroll/periods", input);
}

export function runPeriodAction(id: number, action: PeriodAction): Promise<PeriodV2> {
  return post<PeriodV2>(`payroll/periods/${ref(id)}/${action}`);
}

/** A mistyped open period (DRAFT / CALCULATED) removed with what its calculation made; journaled by the server. */
export function deletePeriodV2(id: number): Promise<{ ok: boolean; id: number; periodStart: string; periodEnd: string }> {
  return post(`payroll/periods/${ref(id)}/delete`);
}

/** A salary change from a day (the month is split by the calendar days each salary is in force); a day inside a closed
 * month is refused (409 `closed_month`): that month's difference is a correction. */
export function saveSalaryChange(employeeRef: string, input: { baseSalary: number; salaryEffectiveFrom: string; salaryReason: string }) {
  return post<{ id: number; baseSalary: number; salaryInForce: number }>(`payroll/employees/${ref(employeeRef)}/profile`, input);
}

export function getPeriodSummary(id: number): Promise<PeriodSummary> {
  return get<PeriodSummary>(`payroll/periods/${ref(id)}/summary`);
}

// ---------------------------------------------------------------- archive and corrections
export async function listArchive(): Promise<ArchivePeriod[]> {
  const { items } = await get<{ items: ArchivePeriod[] }>("payroll/archive");
  return [...items].sort((a, b) => b.periodStart.localeCompare(a.periodStart));
}

export function getArchiveDetail(id: number): Promise<ArchiveDetail> {
  return get<ArchiveDetail>(`payroll/archive/${ref(id)}`);
}

/** Same-origin GET with the session cookie; the browser downloads the .xlsx. */
export const archiveExportUrl = (id: number) => `/api/hr/payroll/archive/${ref(id)}/export`;

export function createCorrection(input: CorrectionInput): Promise<AdjustmentV2> {
  return post<AdjustmentV2>("payroll/corrections", input);
}

// ---------------------------------------------------------------- adjustment types (catalog) and roles
export async function listAdjustmentTypes(): Promise<AdjustmentType[]> {
  const { items } = await get<{ items: AdjustmentType[] }>("payroll/adjustment-types");
  return items;
}

export function createAdjustmentType(input: AdjustmentTypeInput): Promise<AdjustmentType> {
  return post<AdjustmentType>("payroll/adjustment-types", input);
}

export function updateAdjustmentType(id: number, patch: Partial<AdjustmentTypeInput>): Promise<AdjustmentType> {
  return post<AdjustmentType>(`payroll/adjustment-types/${ref(id)}`, patch);
}

export function deleteAdjustmentType(id: number): Promise<{ ok: true; deactivated: boolean }> {
  return post<{ ok: true; deactivated: boolean }>(`payroll/adjustment-types/${ref(id)}/delete`);
}

export async function listPayrollRoles(): Promise<PayrollRole[]> {
  const { items } = await get<{ items: PayrollRole[] }>("payroll/roles");
  return items;
}

// ---------------------------------------------------------------- adjustments (fines, bonuses, corrections)
export async function listAdjustments(params: AdjustmentListParams): Promise<AdjustmentV2[]> {
  const { items } = await get<{ items: AdjustmentV2[] }>("payroll/adjustments", { period: params.period, employee: params.employee, kind: params.kind });
  return items;
}

export function createAdjustment(input: AdjustmentInput): Promise<AdjustmentV2> {
  return post<AdjustmentV2>("payroll/adjustments", input);
}

export function cancelAdjustment(id: number): Promise<AdjustmentV2> {
  return post<AdjustmentV2>(`payroll/adjustments/${ref(id)}/cancel`);
}

// ---------------------------------------------------------------- advances and debts
export async function listAdvances(params: AdvanceListParams): Promise<AdvanceV2[]> {
  const { items } = await get<{ items: AdvanceV2[] }>("payroll/advances", { status: params.status, employee: params.employee });
  return items;
}

export function createAdvance(input: AdvanceInput): Promise<AdvanceV2> {
  return post<AdvanceV2>("payroll/advances", input);
}

export function updateAdvance(id: number, patch: AdvanceUpdate): Promise<AdvanceV2> {
  return post<AdvanceV2>(`payroll/advances/${ref(id)}`, patch);
}

export function cancelAdvance(id: number): Promise<AdvanceV2> {
  return post<AdvanceV2>(`payroll/advances/${ref(id)}/cancel`);
}

// ---------------------------------------------------------------- rules
export function getPayrollRules(): Promise<PayrollRules> {
  return get<PayrollRules>("payroll/rules");
}

export function savePayrollRules(patch: PayrollRulesUpdate): Promise<PayrollRules> {
  return post<PayrollRules>("payroll/rules", patch);
}

// ---------------------------------------------------------------- sales import
export function importSales(request: SalesImportRequest): Promise<SalesImportAnswer> {
  const fields: Record<string, string> = { month: request.month, dryRun: request.dryRun ? "1" : "0" };
  if (request.sheet) fields.sheet = request.sheet;
  if (request.headerRow !== undefined) fields.headerRow = String(request.headerRow);
  if (request.mapping) fields.mapping = JSON.stringify(request.mapping);
  return upload<SalesImportAnswer>("payroll/sales/import", request.file, fields);
}

export async function listSalesFigures(month: string): Promise<SalesFigure[]> {
  const { items } = await get<{ items: SalesFigure[] }>("payroll/sales", { month });
  return items;
}

// ---------------------------------------------------------------- finance MCP
export function getFinanceMcp(): Promise<FinanceMcpState> {
  return get<FinanceMcpState>("payroll/finance-mcp");
}

export function setFinanceMcpToken(request: FinanceMcpTokenRequest): Promise<FinanceMcpTokenAnswer> {
  return post<FinanceMcpTokenAnswer>("payroll/finance-mcp/token", request);
}

// ---------------------------------------------------------------- people to pick
/** The people the signed-in user may pick (their scope, current staff, a new hire too), with the numeric HR id the
 *  v2 endpoints take. */
export async function listPayrollEmployees(): Promise<PayrollEmployeeOption[]> {
  const { items } = await get<{ items: PayrollEmployeeOption[] }>("payroll/people");
  return items;
}
