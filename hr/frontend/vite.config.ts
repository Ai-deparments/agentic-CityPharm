import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

// The HR pages (hrapp/apps/hr) and the sign-in page. Built into hrapp/apps/pages/static/app/hr —
// this app's own folder (the Mini App builds into app/tma, so neither build wipes the other) — and served by Django:
// index.html at /hr/* behind hr.pages (hrapp/apps/pages/views/pages.py: hr_page), login.html at /login.
// Never committed; `npm run build`.
const BACKEND = process.env.BACKEND_URL || "http://127.0.0.1:8245";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "/static/app/hr/",
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  server: {
    host: "127.0.0.1",
    port: 5190,
    strictPort: true,
    proxy: { "/api": BACKEND, "/login": BACKEND, "/brand": BACKEND },
  },
  build: {
    outDir: "../hrapp/apps/pages/static/app/hr",
    emptyOutDir: true,
    chunkSizeWarningLimit: 900,
    assetsInlineLimit: 0, // the CSP has no font-src data: — every asset is a file
    rollupOptions: {
      input: { index: path.resolve(__dirname, "index.html"), login: path.resolve(__dirname, "login.html") },
    },
  },
});
