import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App } from "./App";
import { ToastProvider } from "./components/toast";
import { EnvProvider } from "./lib/env";
import { bootTelegram } from "./lib/telegram";
import "./styles.css";
import { setPageTitle } from "./lib/brand"; // the company's name and colour (GET /api/auth/state)
import { t } from "./i18n";

const root = document.getElementById("root");
if (!root) throw new Error('Root element "#root" is missing');

// Django serves the page at /tma (and /tma/*); the Vite dev server at its base.
const basename = window.location.pathname.startsWith("/tma") ? "/tma" : import.meta.env.BASE_URL.replace(/\/$/, "");

const env = bootTelegram();
setPageTitle(t("app.title"));
const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 20_000, refetchOnWindowFocus: true, retry: 1 } } });

createRoot(root).render(
  <StrictMode>
    <EnvProvider value={env}>
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <BrowserRouter basename={basename}>
            <App />
          </BrowserRouter>
        </ToastProvider>
      </QueryClientProvider>
    </EnvProvider>
  </StrictMode>,
);
