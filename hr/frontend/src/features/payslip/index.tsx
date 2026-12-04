// Payslip feature root (Agent 10). Mounted by the shell at /payslip/*.
// NO-REFERENCE DECISION: the collection has no payslip frame; "My Payslips" reuses the product's
// stat-tile + card-table + right-drawer patterns so it reads as part of the same product.
import { Navigate, Route, Routes } from "react-router";
import { MyPayslipsPage } from "./pages/my-payslips-page";

export default function PayslipFeature() {
  return (
    <Routes>
      <Route index element={<MyPayslipsPage />} />
      <Route path="*" element={<Navigate to="." replace />} />
    </Routes>
  );
}
