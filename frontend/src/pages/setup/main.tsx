/* The setup page (/setup, agentco setup --web). */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../../styles/base.css";
import "./setup.css";
import { applyTheme, savedTheme } from "../../lib/theme";
import { SetupPage } from "./SetupPage";

applyTheme(savedTheme());
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <SetupPage />
  </StrictMode>,
);
