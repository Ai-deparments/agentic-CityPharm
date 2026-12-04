// Payroll feature root (Agent 10). Mounted by the shell at /payroll/*.
import { Navigate, Route, Routes } from "react-router";
import { EmployeePayrollDetailPage } from "./pages/employee-payroll-detail-page";
import { SalarySheetPage } from "./pages/salary-sheet-page";
import { PayrollSettingsPage } from "./pages/payroll-settings-page";
import { AdjustmentsPage } from "./pages/adjustments-page";
import { ArchiveDetailPage } from "./pages/archive-detail-page";
import { PeriodSummaryPage } from "./pages/period-summary-page";
import { PeriodsPage } from "./pages/periods-page";
import { RulesPage } from "./pages/rules-page";

export default function PayrollFeature() {
  return (
    <Routes>
      <Route index element={<Navigate to="employee" replace />} />
      <Route path="employee" element={<SalarySheetPage />} />
      <Route path="employee/:employeeId" element={<EmployeePayrollDetailPage />} />
      <Route path="settings" element={<PayrollSettingsPage />} />
      <Route path="periods" element={<PeriodsPage />} />
      <Route path="periods/archive/:periodId" element={<ArchiveDetailPage />} />
      <Route path="periods/:periodId" element={<PeriodSummaryPage />} />
      <Route path="adjustments" element={<AdjustmentsPage />} />
      <Route path="rules" element={<RulesPage />} />
      <Route path="*" element={<Navigate to="employee" replace />} />
    </Routes>
  );
}
