/* The sign-in page (/login). */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../../styles/base.css";
import "./login.css";
import { applyTheme, savedTheme } from "../../lib/theme";
import { LoginPage } from "./LoginPage";

applyTheme(savedTheme());
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <LoginPage />
  </StrictMode>,
);
