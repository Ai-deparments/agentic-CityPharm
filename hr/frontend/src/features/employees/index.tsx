// Employees feature root (Agent 06). Relative routes under /employees/*.
import { Route, Routes } from "react-router";
import { DirectoryPage } from "./pages/DirectoryPage";
import { EmployeeDetailPage } from "./pages/EmployeeDetailPage";
import { ManageEmployeesPage } from "./pages/ManageEmployeesPage";
import { ReytingPage } from "./pages/ReytingPage";
import { TuzilmaPage } from "@/features/tuzilma/TuzilmaPage";

export default function EmployeesFeature() {
  return (
    <Routes>
      <Route index element={<ManageEmployeesPage />} />
      <Route path="directory" element={<DirectoryPage />} />
      <Route path="org-chart" element={<TuzilmaPage />} />
      <Route path="reyting" element={<ReytingPage />} />
      <Route path=":employeeId" element={<EmployeeDetailPage />} />
    </Routes>
  );
}
