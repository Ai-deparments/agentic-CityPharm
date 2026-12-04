// Time Off feature root (Agent 08). Mounted by the shell at `/time-off/*`; routes here are relative.
// 03.12: HR's cabinet only — «Soʻrovlar» (decide, add a leave) and «Kalendar»; an employee asks in the HR bot's Mini App.
import { Navigate, Route, Routes } from "react-router";
import { CalendarPage } from "./pages/calendar";
import { RequestsPage } from "./pages/requests";
import { TimeOffSettingsPage } from "./pages/time-off-settings";

export default function TimeOffFeature() {
  return (
    <Routes>
      <Route index element={<Navigate to="requests" replace />} />
      <Route path="requests" element={<RequestsPage />} />
      <Route path="calendar" element={<CalendarPage />} />
      <Route path="team" element={<Navigate to="../calendar" replace />} />
      <Route path="employee" element={<Navigate to="../requests" replace />} />
      <Route path="settings" element={<TimeOffSettingsPage />} />
      <Route path="settings/:section" element={<TimeOffSettingsPage />} />
      <Route path="*" element={<Navigate to="requests" replace />} />
    </Routes>
  );
}
