/* The monitor (/). */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../../styles/base.css";
import "./monitor.css";
import "./lists.css";
import "./citypharm.css";
import "./taminot/taminot.css";
import { applyTheme, savedTheme } from "../../lib/theme";
import { MonitorPage } from "./MonitorPage";

applyTheme(savedTheme());
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <MonitorPage />
  </StrictMode>,
);
