// Messages feature root (Agent 14). Mounted by the shell at /messages/*; routes are relative.
import { Route, Routes } from "react-router";
import { MessagesPage } from "./pages/MessagesPage";

export default function MessagesFeature() {
  return (
    <Routes>
      <Route index element={<MessagesPage />} />
    </Routes>
  );
}
