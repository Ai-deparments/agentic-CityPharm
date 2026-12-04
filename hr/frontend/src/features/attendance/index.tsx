// Attendance feature root (Agent 07). Mounted by the shell at /attendance/*; routes are relative.
import { Navigate, Route, Routes } from "react-router";
import { EmployeeAttendancePage } from "./pages/employee-attendance";
import { AttendanceSettingsPage } from "./pages/settings";
import { ShiftPage } from "./pages/smena";

export default function AttendanceFeature() {
  return (
    <Routes>
      <Route index element={<Navigate to="smena" replace />} />
      <Route path="team" element={<EmployeeAttendancePage scope="team" />} />
      <Route path="employee" element={<EmployeeAttendancePage scope="all" />} />
      <Route path="smena" element={<ShiftPage />} />
      <Route path="settings" element={<AttendanceSettingsPage />} />
      <Route path="*" element={<Navigate to="smena" replace />} />
    </Routes>
  );
}
