import { Route, Routes } from "react-router";
import { ReportPage } from "./pages/report-page";
import { ReportsIndexPage } from "./pages/reports-index-page";

/** Reports module (frames 97–106): `/reports` index and `/reports/:reportKey` detail pages. */
export default function ReportsFeature() {
  return (
    <Routes>
      <Route index element={<ReportsIndexPage />} />
      <Route path=":reportKey" element={<ReportPage />} />
    </Routes>
  );
}
