// Wire shapes of the payroll v2 endpoints (/api/hr/payroll/periods, adjustments, advances, rules, sales, finance-mcp).
// Money is always an integer number of MINOR units (tiyin, 1 so'm = 100) here; the components convert for display.

/** Integer tiyin. */
export type Minor = number;

export type PeriodStatus = "DRAFT" | "CALCULATED" | "FROZEN" | "PAID";
export const PERIOD_STATUSES: readonly PeriodStatus[] = ["DRAFT", "CALCULATED", "FROZEN", "PAID"];

export interface PeriodV2 {
  id: number;
  legacyId: string | null;
  payCycleId: number | null;
  periodStart: string;
  periodEnd: string;
  payDate: string | null;
  status: PeriodStatus;
  records: number;
  closed: boolean;
  calculatedAt: string | null;
  frozenAt: string | null;
  paidAt: string | null;
  /** Changed after the calculation: recalculate before freezing (the server refuses a stale freeze, 409 `stale`). */
  stale: boolean;
  staleSince: string | null;
  staleReasons: StaleReason[];
}

/** What changed after the calculation (migration 0007_payroll_fix; 0010_payroll_fix2: a person's data, the pay cycle,
 * attendance, and `inputs` — found by the freeze's own recalculation). */
export type StaleReason =
  | "adjustment"
  | "correction"
  | "advance"
  | "sales"
  | "manual"
  | "salary"
  | "rules"
  | "employee"
  | "cycle"
  | "attendance"
  | "inputs";

export type PeriodAction = "calculate" | "freeze" | "mark-paid";

export type LineCategory =
  | "RECURRING"
  | "ONE_OFF"
  | "OFFSET"
  | "OVERTIME"
  | "DEDUCTION"
  | "COMMISSION"
  | "KPI"
  | "SENIORITY"
  | "BONUS"
  | "FINE"
  | "ADVANCE"
  | "DEBT"
  | "CORRECTION";

export interface LineV2 {
  id: number;
  category: LineCategory;
  label: string;
  labelRu: string;
  reason: string;
  reasonRu: string;
  /** Signed: negative = deduction. */
  amount: Minor;
}

export interface PeriodRecordRow {
  recordId: number;
  employeeId: number;
  name: string;
  employeeNo: string;
  department: string;
  base: Minor;
  actual: Minor;
  gross: Minor;
  totalDeductions: Minor;
  net: Minor;
  lines: LineV2[];
  /** How the base was split by days (a salary changed inside the month, or the last working day fell in it); "" = one
   * salary for the whole month. */
  baseReason?: string;
  baseReasonRu?: string;
}

export interface PeriodTotals {
  employees: number;
  gross: Minor;
  deductions: Minor;
  net: Minor;
  byCategory: Record<string, Minor>;
}

export type PeriodWarningCode = "no_sales_import" | "no_base_salary" | "negative_net" | "open_advances_capped";

export interface PeriodWarning {
  code: PeriodWarningCode | string;
  count: number;
}

export interface PeriodSummary {
  period: PeriodV2;
  totals: PeriodTotals;
  warnings: PeriodWarning[];
  records: PeriodRecordRow[];
}

export interface ArchivePeriod extends PeriodV2 {
  employees: number;
  gross: Minor;
  deductions: Minor;
  net: Minor;
}

export interface ArchiveDetail {
  period: PeriodV2;
  totals: PeriodTotals;
  records: PeriodRecordRow[];
}

export interface CorrectionInput {
  employeeId: number;
  correctsPeriodId: number;
  /** Signed: positive = pay more, negative = take back. */
  amount: Minor;
  reason: string;
}

export type AdjustmentKind = "FINE" | "BONUS";
export type AdjustmentMethod = "FIXED" | "PERCENT";

export interface AdjustmentType {
  id: number;
  key: string;
  kind: AdjustmentKind;
  labelUz: string;
  labelRu: string;
  method: AdjustmentMethod;
  amount: Minor;
  percent: string;
  allowedRoles: string[];
  active: boolean;
  usedCount: number;
}

export type AdjustmentTypeInput = Omit<AdjustmentType, "id" | "usedCount" | "key"> & { key?: string };

export interface PayrollRole {
  key: string;
  name: string;
}

export interface AdjustmentDetail {
  days?: { date: string; minutes: number }[];
  unit?: string;
  units?: number;
}

export interface AdjustmentV2 {
  id: number;
  employeeId: number;
  employeeName: string;
  employeeNo: string;
  periodId: number;
  periodStart: string;
  periodEnd: string;
  periodStatus: PeriodStatus;
  kind: AdjustmentKind | "CORRECTION";
  typeId: number | null;
  typeLabel: string;
  reason: string;
  method: AdjustmentMethod;
  amount: Minor;
  percent: string;
  /** Signed effect on net once calculated, null before. */
  effectiveAmount: Minor | null;
  source: "MANUAL" | "ATTENDANCE";
  status: "ACTIVE" | "CANCELLED";
  occurredOn: string | null;
  note: string;
  detail: AdjustmentDetail;
  correctsPeriodId: number | null;
  correctsPeriod: string | null;
  createdBy: string;
  createdAt: string;
  editable: boolean;
}

export interface AdjustmentListParams {
  period?: string;
  employee?: string;
  kind?: string;
}

export interface AdjustmentInput {
  employeeId: number;
  periodId: number;
  typeId?: number;
  kind?: AdjustmentKind;
  amount?: Minor;
  reason?: string;
  occurredOn?: string;
  note?: string;
}

export type AdvanceKind = "ADVANCE" | "DEBT";
export type AdvanceStatus = "OPEN" | "CLOSED" | "CANCELLED";

export interface AdvanceRepayment {
  periodId: number;
  periodStart: string;
  periodEnd: string;
  periodStatus: PeriodStatus;
  amount: Minor;
}

export interface AdvanceV2 {
  id: number;
  employeeId: number;
  employeeName: string;
  employeeNo: string;
  kind: AdvanceKind;
  label: string;
  principal: Minor;
  installment: Minor;
  /** YYYY-MM */
  startMonth: string;
  issuedOn: string;
  status: AdvanceStatus;
  repaid: Minor;
  balance: Minor;
  repayments: AdvanceRepayment[];
  createdAt: string;
}

export interface AdvanceListParams {
  status?: AdvanceStatus | "";
  employee?: string;
}

export interface AdvanceInput {
  employeeId: number;
  kind: AdvanceKind;
  label: string;
  principal: Minor;
  installment: Minor;
  startMonth: string;
  issuedOn: string;
}

export interface AdvanceUpdate {
  label?: string;
  installment?: Minor;
  startMonth?: string;
}

export interface SalesRule {
  key: string;
  enabled: boolean;
  percent: string;
  labelUz: string;
  labelRu: string;
}

export interface KpiTier {
  id?: number;
  minSales: Minor;
  percent: string;
}

export type SeniorityRepeat = "MONTHLY" | "ONCE";

export interface SeniorityRule {
  id?: number;
  months: number;
  amount: Minor;
  repeat: SeniorityRepeat;
  label: string;
}

export type LatenessUnit = "MINUTE" | "HOUR" | "DAY";

export interface LatenessRule {
  enabled: boolean;
  unit: LatenessUnit;
  amount: Minor;
  graceMinutes: number;
  monthlyCap: Minor;
  labelUz: string;
  labelRu: string;
}

export interface PayrollRules {
  sales: SalesRule | null;
  kpiTiers: KpiTier[];
  seniority: SeniorityRule[];
  lateness: LatenessRule;
}

export interface PayrollRulesUpdate {
  sales?: Omit<SalesRule, "key"> & { key?: string };
  kpiTiers?: KpiTier[];
  seniority?: SeniorityRule[];
  lateness?: LatenessRule;
}

export interface SalesMapping {
  seller: string;
  amount: string;
  date: string;
}

export interface SalesImportRequest {
  file: File;
  month: string;
  dryRun: boolean;
  sheet?: string;
  headerRow?: number;
  mapping?: SalesMapping;
}

export interface SalesImportAnswer {
  file: string;
  sheets: string[];
  sheet: string;
  headerRow: number;
  headers: string[];
  samples: Record<string, unknown[]>;
  guess: Record<string, string>;
  mapping: Record<string, string>;
  months: string[];
  closedMonths: string[];
  rows: number;
  matched: { employeeId: number; name: string; employeeNo: string; month: string; amount: Minor; rows: number }[];
  unmatched: { seller: string; amount: Minor; rows: number }[];
  /** Matched but never saved: the importer's own sales, or (a manager) someone who is not a direct report. */
  refused?: { employeeId: number; name: string; employeeNo: string; month: string; amount: Minor; rows: number; reason: "self" | "not_direct" }[];
  /** Rows whose amount reads two ways ("0.500", "1500.000"): shown, never guessed; a save is refused while there is one. */
  /** `ambiguous`: the separators read two ways; `unreadable`: a word other than the currency ("15 mln") or not a number. */
  badRows?: { row: number; seller: string; value: string; reason: "ambiguous" | "unreadable" }[];
  badRowsCount?: number;
  saved: boolean;
  importId: number | null;
}

export interface SalesFigure {
  employeeId: number;
  name: string;
  employeeNo: string;
  month: string;
  amount: Minor;
  importId: number | null;
}

export interface FinanceMcpCall {
  at: string;
  tool: string;
  ok: boolean;
}

export interface FinanceMcpState {
  url: string;
  envVar: string;
  tokenSet: boolean;
  fingerprint: string | null;
  lastCalls: FinanceMcpCall[];
}

export type FinanceMcpTokenRequest = { generate: true } | { token: string } | { clear: true };

export type FinanceMcpTokenAnswer = FinanceMcpState & { token?: string };

/** One person to pick in the forms: the numeric HR employee id plus what the picker shows. */
export interface PayrollEmployeeOption {
  id: number;
  name: string;
  employeeNo: string;
  department: string;
}
