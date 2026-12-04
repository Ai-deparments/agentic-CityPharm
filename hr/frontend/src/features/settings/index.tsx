// Settings feature root (Agent 13). Mounted by the shell at /settings/*; renders relative routes.
import { Navigate, Route, Routes } from "react-router";
import { SettingsLayout } from "./components/SettingsLayout";
import { CompanyInfoPage } from "./pages/CompanyInfoPage";
import { OfficesPage } from "./pages/OfficesPage";
import { DepartmentsPage } from "./pages/DepartmentsPage";
import { JobTitlesPage } from "./pages/JobTitlesPage";
import { WorkSchedulesPage } from "./pages/WorkSchedulesPage";
import { RolesPage } from "./pages/RolesPage";
import { RoleDetailPage } from "./pages/RoleDetailPage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { HhPage } from "./pages/HhPage";
import { SubscriptionPage } from "./pages/SubscriptionPage";
import { PasswordPage } from "./pages/PasswordPage";
import { NotificationsPage } from "./pages/NotificationsPage";
import { SettingsMapPage } from "./pages/SettingsMapPage";

export default function SettingsFeature() {
  return (
    <Routes>
      <Route index element={<SettingsMapPage />} />
      <Route element={<SettingsLayout />}>
        <Route path="company" element={<CompanyInfoPage />} />
        <Route path="offices" element={<OfficesPage />} />
        <Route path="departments" element={<DepartmentsPage />} />
        <Route path="job-titles" element={<JobTitlesPage />} />
        <Route path="work-schedules" element={<WorkSchedulesPage />} />
        <Route path="permissions" element={<RolesPage />} />
        <Route path="permissions/:roleId" element={<RoleDetailPage />} />
        <Route path="integrations" element={<IntegrationsPage />} />
        <Route path="hh" element={<HhPage />} />
        <Route path="subscription" element={<SubscriptionPage />} />
        <Route path="password" element={<PasswordPage />} />
        <Route path="notifications" element={<NotificationsPage />} />
        <Route path="*" element={<Navigate to="/settings" replace />} />
      </Route>
    </Routes>
  );
}
