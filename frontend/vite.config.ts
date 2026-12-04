/// <reference types="vitest/config" />
/* The web pages, built into agentco/apps/pages/static/app: one HTML file per page (Django's agentco/apps/pages serves it,
   after checking who may open it), its scripts and styles under assets/, nothing inline (the CSP is 'self').
   `npm run dev` serves the pages from here and passes /api to the pages' server (./bin/agentco ui, port 8200). */
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { stamp } from "./tools/stamp.ts";

const here = (path: string) => fileURLToPath(new URL(path, import.meta.url));
const OUT = here("../agentco/apps/pages/static/app");

export default defineConfig({
  base: "/static/app/",
  plugins: [react(), stamp(here("."), OUT)],
  build: {
    outDir: OUT,
    emptyOutDir: true,
    modulePreload: { polyfill: false },               // today's browsers only: no polyfill code in the pages
    rolldownOptions: {
      input: { login: here("login.html"), board: here("board.html"), setup: here("setup.html"), monitor: here("monitor.html") },
      output: {
        codeSplitting: {                                   // what every page shares, under names that say so
          groups: [
            { name: "react", test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/ },
            // base.css rides with the shared code, so every page loads it before its own; a stylesheet that only some
            // pages share (chrome.css) is @imported by their own CSS instead: alone in a chunk, Vite would add it after it
            { name: "shared", test: /src[\\/](lib[\\/]|components[\\/]|styles[\\/]base\.css$)/ },
          ],
        },
      },
    },
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:8200" },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    restoreMocks: true,
    unstubGlobals: true,
  },
});
