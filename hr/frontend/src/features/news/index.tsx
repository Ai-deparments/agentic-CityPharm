// News feature root (Agent 14). Mounted by the shell at /news/*; routes are relative.
import { Route, Routes } from "react-router";
import { NewsDetailPage } from "./pages/NewsDetailPage";
import { NewsFormPage } from "./pages/NewsFormPage";
import { NewsListPage } from "./pages/NewsListPage";

export default function NewsFeature() {
  return (
    <Routes>
      <Route index element={<NewsListPage />} />
      <Route path="new" element={<NewsFormPage mode="create" />} />
      <Route path=":newsId" element={<NewsDetailPage />} />
      <Route path=":newsId/edit" element={<NewsFormPage mode="edit" />} />
    </Routes>
  );
}
