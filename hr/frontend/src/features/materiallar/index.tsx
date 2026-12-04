// Materials and lessons (HR agents' own files; onboarding lessons and results). Mounted by the shell at /materiallar/*.
import { Route, Routes } from "react-router";
import { LessonsPage } from "./LessonsPage";
import { MaterialsPage } from "./MaterialsPage";

export default function MateriallarFeature() {
  return (
    <Routes>
      <Route index element={<MaterialsPage />} />
      <Route path="darslar" element={<LessonsPage />} />
    </Routes>
  );
}
