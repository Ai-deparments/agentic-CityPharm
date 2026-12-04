/* The test board (/board). */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../../styles/base.css";
import "./board.css";
import { applyTheme, savedTheme } from "../../lib/theme";
import { BoardPage } from "./BoardPage";

applyTheme(savedTheme());
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BoardPage />
  </StrictMode>,
);
