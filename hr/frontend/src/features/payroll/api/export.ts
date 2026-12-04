// Client-side CSV download for the "Yuklab olish" button on the Payroll list. Headers come from the dictionary.
import { t } from "@/i18n";
import type { PayrollRow } from "../data/types";

const escapeCell = (value: string | number) => {
  const text = String(value);
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
};

export function payrollRowsToCsv(rows: readonly PayrollRow[]): string {
  const header = [
    t("payroll.column.employee"),
    t("payroll.column.email"),
    t("payroll.column.employeeNo"),
    t("payroll.column.totalComp"),
    t("payroll.column.salary"),
    t("payroll.column.actual"),
    t("payroll.column.recurring"),
    t("payroll.column.oneOff"),
    t("payroll.column.offset"),
    t("payroll.detail.overtime"),
  ];
  const lines = rows.map((row) =>
    [row.name, row.email, row.employeeNo, row.totalComp, row.salary, row.actual, row.recurring, row.oneOff, row.offset, row.overtime].map(escapeCell).join(","),
  );
  return [header.join(","), ...lines].join("\n");
}

export function downloadTextFile(fileName: string, content: string, mime = "text/csv;charset=utf-8") {
  try {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = fileName;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    return true;
  } catch (error) {
    console.error("Payroll export failed", error);
    return false;
  }
}
