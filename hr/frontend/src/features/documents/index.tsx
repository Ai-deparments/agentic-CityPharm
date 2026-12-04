import { Route, Routes } from "react-router";
import { DocumentsPage } from "./pages/DocumentsPage";
import { FolderPage } from "./pages/FolderPage";

/** Documents module (Agent 11): folder list (frames 77, 80, 81) and folder detail (frames 78, 79). */
export default function DocumentsFeature() {
  return (
    <Routes>
      <Route index element={<DocumentsPage />} />
      <Route path=":folderId" element={<FolderPage />} />
    </Routes>
  );
}
