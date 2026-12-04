// Payslip domain types (employee self-service). NO REFERENCE SCREEN exists for /payslip — see index.tsx.

export interface PayslipLine {
  label: string;
  amount: number;
}

export type PayslipStatus = "PAID" | "PROCESSING";

export interface Payslip {
  id: string;
  employeeId: string;
  /** ISO first day of the month. */
  periodStart: string;
  /** ISO last day of the month. */
  periodEnd: string;
  payDate: string;
  status: PayslipStatus;
  earnings: PayslipLine[];
  deductions: PayslipLine[];
  grossPay: number;
  totalDeductions: number;
  netPay: number;
  workedDays: number;
  overtimeMinutes: number;
  bank: { bankName: string; accountNumber: string };
}
