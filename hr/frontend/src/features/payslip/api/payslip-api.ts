// Typed async payslip services for the signed-in employee, over /api/hr/payslips (their own payslips only: the server
// decides whose). The server keeps money in minor units (tiyin); the UI's types are whole so'm.
import { t } from "@/i18n";
import { HttpError, get } from "@/lib/http";
import { formatDate, formatMoney } from "@/lib/format";
import type { Payslip, PayslipLine } from "../data/types";

export interface PayslipListParams {
  year: string;
  query?: string;
}

type ApiPayslip = Omit<Payslip, "id" | "employeeId"> & { id: number; legacyId: string | null; employeeId: number };

const som = (minor: number) => Math.round(minor / 100);
const lineOf = (line: PayslipLine): PayslipLine => ({ label: line.label, amount: som(line.amount) });

const payslipOf = (raw: ApiPayslip): Payslip => ({
  id: String(raw.id),
  employeeId: String(raw.employeeId),
  periodStart: raw.periodStart,
  periodEnd: raw.periodEnd,
  payDate: raw.payDate,
  status: raw.status,
  earnings: raw.earnings.map(lineOf),
  deductions: raw.deductions.map(lineOf),
  grossPay: som(raw.grossPay),
  totalDeductions: som(raw.totalDeductions),
  netPay: som(raw.netPay),
  workedDays: raw.workedDays,
  overtimeMinutes: raw.overtimeMinutes,
  bank: { bankName: raw.bank.bankName, accountNumber: raw.bank.accountNumber },
});

export async function listMyPayslips(params: PayslipListParams): Promise<Payslip[]> {
  const { items } = await get<{ items: ApiPayslip[] }>("payslips", { year: params.year });
  const query = params.query?.trim().toLowerCase() ?? "";
  return items
    .map(payslipOf)
    .filter((slip) => !query || slip.periodStart.includes(query) || slip.status.toLowerCase().includes(query))
    .sort((a, b) => b.periodStart.localeCompare(a.periodStart));
}

export async function getPayslip(id: string | number): Promise<Payslip | undefined> {
  try {
    return payslipOf(await get<ApiPayslip>(`payslips/${encodeURIComponent(String(id))}`));
  } catch (error) {
    if (error instanceof HttpError && error.status === 404) return undefined;
    throw error;
  }
}

export async function listPayslipYears(): Promise<string[]> {
  const { items } = await get<{ items: string[] }>("payslips/years");
  return items;
}

/** The plain-text payslip (Uzbek) offered for download, built from the payslip the server already answered. */
export async function requestPayslipFile(slip: Payslip): Promise<string> {
  const line = (label: string, amount: number) => `${label.padEnd(34)}${formatMoney(amount).padStart(22)}`;
  return [
    `${t("payslip.file.title")} ${formatDate(slip.periodStart)} - ${formatDate(slip.periodEnd)}`,
    `${t("payslip.file.payDate")}: ${formatDate(slip.payDate)}`,
    "",
    t("payslip.file.earnings"),
    ...slip.earnings.map((item) => line(item.label, item.amount)),
    line(t("payslip.file.grossPay"), slip.grossPay),
    "",
    t("payslip.file.deductions"),
    ...slip.deductions.map((item) => line(item.label, item.amount)),
    line(t("payslip.file.totalDeductions"), slip.totalDeductions),
    "",
    line(t("payslip.file.netPay"), slip.netPay),
  ].join("\n");
}
