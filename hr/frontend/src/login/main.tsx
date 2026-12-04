// The sign-in page (/login): its own Vite entry (login.html), the same design as the HR pages (globals.css + brand.css).
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@/styles/globals.css";
import "@/styles/brand.css";
import "@/lib/brand"; // the company's name, colour, logo and languages (GET /api/auth/state)
import { applyTheme, readInitialTheme } from "@/app/ui-store";
import { markEmbedded } from "@/lib/embedded";
import { LoginPage } from "./LoginPage";

applyTheme(readInitialTheme());
markEmbedded(); // in the platform's frame the sign-in page shows as it is; the class is only a mark

const container = document.getElementById("root");
if (!container) throw new Error('Root element "#root" is missing from login.html');

createRoot(container).render(
  <StrictMode>
    <LoginPage />
  </StrictMode>,
);
