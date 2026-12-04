// Payroll domain types. Money is stored as whole so'm (UZS) numbers and formatted with formatMoney at render time.

export interface MoneyItem {
  label: string;
  amount: number;
}

export type OvertimeType = "Regular" | "Weekend" | "Holiday";

export interface OvertimeEntry {
  /** Signed minutes; negative = hours still owed (deficit converted to OT), positive = paid overtime. */
  minutes: number;
  type: OvertimeType;
  amount: number;
}

/** One employee's payroll for one monthly period. */
export interface PayrollRecord {
  id: string;
  employeeId: string;
  /** ISO first day of the month, e.g. "2023-02-01". */
  periodStart: string;
  /** ISO last day of the month. */
  periodEnd: string;
  salary: number;
  actual: number;
  recurringItems: MoneyItem[];
  oneOffItems: MoneyItem[];
  offsetItems: MoneyItem[];
  overtimeEntries: OvertimeEntry[];
  attendance: {
    deficitMinutes: number;
    actualMinutes: number;
  };
  carryOverMinutes: number;
}

export interface Dependent {
  name: string;
  relationship: "Spouse" | "Child" | "Parent";
}

export interface BankInformation {
  bankName: string;
  branch: string;
  swift: string | null;
  accountName: string;
  accountNumber: string;
  iban: string | null;
}

export interface EmployeePayrollProfile {
  id: string; // employeeId
  bank: BankInformation;
  dependents: Dependent[];
  lastWorkingDate: string | null;
  /** The monthly salary in force today, in minor units (tiyin), from the salary history. */
  salaryInForce: number | null;
}

export interface DateRange {
  from: string;
  to: string;
}

/** Aggregated row of the Employee Payroll table for the selected range. */
export interface PayrollRow {
  id: string; // employeeId
  employeeId: string;
  employeeNo: string;
  name: string;
  email: string;
  avatarTint: import("@/data/people").AvatarTint;
  department: string;
  periods: number;
  totalComp: number;
  salary: number;
  actual: number;
  recurring: number;
  oneOff: number;
  offset: number;
  overtime: number;
}

export interface PayrollListParams extends DateRange {
  query?: string;
  department?: string;
}

export interface EmployeePayrollDetail {
  /** What the payroll API answers about the person (no phone, birth date or other personal fields). */
  employee: Pick<
    import("@/data/people").Employee,
    "id" | "employeeNo" | "name" | "email" | "jobTitle" | "department" | "office" | "status" | "employmentType" | "joinDate" | "avatarTint"
  >;
  range: DateRange;
  totals: Omit<PayrollRow, "id" | "employeeId" | "employeeNo" | "name" | "email" | "avatarTint" | "department">;
  recurringItems: (MoneyItem & { period: string })[];
  oneOffItems: (MoneyItem & { period: string })[];
  offsetItems: (MoneyItem & { period: string })[];
  overtimeEntries: (OvertimeEntry & { period: string })[];
  attendance: { periodStart: string; periodEnd: string; deficitMinutes: number; actualMinutes: number }[];
  carryOverMinutes: number;
  profile: EmployeePayrollProfile;
}

export type SalaryBasis = "fixed-day" | "calendar-day";

export interface PayrollSettings {
  id: "general";
  currency: string;
  salaryBasis: SalaryBasis;
  workingDays: number;
  overtimeMultiplier: string;
  overtimeRounding: string;
  components: { key: string; label: string; enabled: boolean; taxable: boolean }[];
}

export type RepeatUnit = "Weekly" | "Monthly" | "Quarterly";
export type EligibilityCriteria = "all-active" | "fulltime" | "contractor" | "parttime";

export interface PayCycle {
  id: string;
  name: string;
  description: string;
  repeatEvery: number;
  repeatUnit: RepeatUnit;
  cutOffDate: string;
  personInChargeId: string;
  reviewDaysBefore: number;
  criteria: EligibilityCriteria;
  createdAt: string;
}

export type PayCycleInput = Omit<PayCycle, "id" | "createdAt">;
