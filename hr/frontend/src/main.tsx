import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router/dom";
import { z } from "zod";
import "@/styles/globals.css";
import "@/styles/brand.css"; // the company's colours over the design (palette.css)
import "@/lib/brand"; // asks the server for the company's name, colour and languages (before the first paint uses them)
import { AppProviders } from "./app/providers";
import { router } from "./app/router";
import { applyTextSize, applyTheme, readInitialTextSize, readInitialTheme } from "./app/ui-store";
import { markEmbedded } from "@/lib/embedded";
import { useLocaleStore } from "./i18n";

// The platform's CSP has no 'unsafe-eval': zod must not try `new Function` (its compiled fast path), not even to probe.
z.config({ jitless: true });

// Theme bootstrap: set <html data-theme> before the first paint so there is no light/dark flash.
applyTheme(readInitialTheme());
applyTextSize(readInitialTextSize());
markEmbedded(); // inside the platform's frame: <html class="hr-embedded">, no menu of our own (AppShell)
document.documentElement.lang = useLocaleStore.getState().locale;

const container = document.getElementById("root");
if (!container) throw new Error('Root element "#root" is missing from index.html');

createRoot(container).render(
  <StrictMode>
    <AppProviders>
      <RouterProvider router={router} />
    </AppProviders>
  </StrictMode>,
);
