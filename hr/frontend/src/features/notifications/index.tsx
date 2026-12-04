// Notifications feature root (Agent 14). Mounted by the shell at /notifications/*; routes are relative.
import { Route, Routes } from "react-router";
import { NotificationSettingsPage } from "./pages/NotificationSettingsPage";
import { NotificationsPage } from "./pages/NotificationsPage";

export default function NotificationsFeature() {
  return (
    <Routes>
      <Route index element={<NotificationsPage />} />
      <Route path="settings" element={<NotificationSettingsPage />} />
    </Routes>
  );
}
