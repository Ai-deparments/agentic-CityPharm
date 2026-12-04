// Checklists feature root (Agent 12). Mounted by the shell at /checklist/* — routes here are relative.
import { Navigate, Route, Routes } from "react-router";
import { PersonPage } from "./pages/PersonPage";
import { RunsPage } from "./pages/RunsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TasksPage } from "./pages/TasksPage";
import { TemplateDetailPage } from "./pages/TemplateDetailPage";
import { TodosPage } from "./pages/TodosPage";

export default function ChecklistsFeature() {
  return (
    <Routes>
      <Route index element={<Navigate to="todos" replace />} />
      <Route path="todos" element={<TodosPage />} />
      <Route path="onboarding" element={<RunsPage kind="onboarding" />} />
      <Route path="probation" element={<RunsPage kind="probation" />} />
      <Route path="offboarding" element={<RunsPage kind="offboarding" />} />
      <Route path="tasks" element={<TasksPage />} />
      <Route path="people/:employeeId" element={<PersonPage />} />
      <Route path="settings" element={<SettingsPage />} />
      <Route path="settings/templates/:templateId" element={<TemplateDetailPage />} />
      <Route path="*" element={<Navigate to="todos" replace />} />
    </Routes>
  );
}
