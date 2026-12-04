import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

// The attendance Mini App (Keldim / Ketdim) of the HR app. Built into hrapp/apps/pages/static/app/tma (its own
// folder: the HR pages build into app/hr, so neither build wipes the other) and served by Django at /tma
// (pages.py: tma_page → app/tma/index.html) — never committed, like the other built pages. The API is /api/hr/tma/* on the same origin.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const backend = env.BACKEND_URL || "http://127.0.0.1:8245";
  return {
    plugins: [react(), tailwindcss()],
    base: "/static/app/tma/",
    resolve: { alias: { "@": path.resolve(__dirname, "src") } },
    server: {
      host: "127.0.0.1",
      port: 5197,
      strictPort: true,
      proxy: { "/api": { target: backend, changeOrigin: true } },
    },
    build: {
      outDir: "../hrapp/apps/pages/static/app/tma",
      emptyOutDir: true,
      assetsInlineLimit: 0, // the CSP has no data: fonts — every asset is a file
    },
  };
});
