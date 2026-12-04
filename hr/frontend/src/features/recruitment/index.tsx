import { Navigate, Route, Routes } from "react-router";
import { JobsPage } from "./pages/JobsPage";
import { JobDetailPage } from "./pages/JobDetailPage";
import { CandidatesPage } from "./pages/CandidatesPage";
import { RecruitmentSettingsPage } from "./pages/RecruitmentSettingsPage";
import { InboundPage } from "./pages/InboundPage";
import { ReservePage } from "./pages/ReservePage";
import { OutreachPage } from "./pages/OutreachPage";
import { CandidateCardPage } from "./pages/CandidateCardPage";
import { LessonsPage } from "./pages/LessonsPage";
import { LivePage } from "./pages/LivePage";
import { ZaxiraAddPage, ZaxiraFormPage, ZaxiraPage } from "./pages/ZaxiraPage";

/** Recruitment feature root — mounted by the shell at `/recruitment/*`. */
export default function RecruitmentFeature() {
  return (
    <Routes>
      <Route index element={<Navigate to="jobs" replace />} />
      <Route path="jobs" element={<JobsPage />} />
      <Route path="jobs/:jobId" element={<JobDetailPage />} />
      <Route path="candidates" element={<CandidatesPage />} />
      <Route path="settings" element={<RecruitmentSettingsPage />} />
      <Route path="settings/:section" element={<RecruitmentSettingsPage />} />
      <Route path="inbound" element={<InboundPage />} />
      <Route path="reserve" element={<ReservePage />} />
      <Route path="outreach" element={<OutreachPage />} />
      <Route path="card/:cardId" element={<CandidateCardPage />} />
      <Route path="lessons" element={<LessonsPage />} />
      <Route path="jonli" element={<LivePage />} />
      <Route path="zaxira" element={<ZaxiraPage />} />
      <Route path="zaxira/new" element={<ZaxiraFormPage />} />
      <Route path="zaxira/add" element={<ZaxiraAddPage />} />
      <Route path="zaxira/:profileId" element={<ZaxiraFormPage />} />
      <Route path="*" element={<Navigate to="jobs" replace />} />
    </Routes>
  );
}
