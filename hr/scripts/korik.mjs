// Every sidebar page of the HR cabinet on a stand, signed in, at 1440 and 390 px: a screenshot each, and a list of the
// pages that show an error (React's "Application error", an error boundary, a failed API call, a console error).
//
//   PLAYWRIGHT=/path/to/node_modules/playwright BASE=http://127.0.0.1:8245 LOGIN=… PASSWORD=… OUT=/tmp/shots \
//     node scripts/korik.mjs
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const BASE = process.env.BASE || "http://127.0.0.1:8245";
const OUT = process.env.OUT || "/tmp/hr-shots";
const ROUTES = (process.env.ROUTES || "").split(",").filter(Boolean);
fs.mkdirSync(OUT, { recursive: true });

const navSource = fs.readFileSync(path.join(path.dirname(new URL(import.meta.url).pathname), "../frontend/src/app/nav.ts"), "utf8");
const fromNav = [...new Set([...navSource.matchAll(/to: "(\/[^"#]*)"/g)].map((m) => m[1]))];
const routes = ROUTES.length ? ROUTES : ["/", ...fromNav];

const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});
const report = [];
for (const width of [1440, 390]) {
  const context = await browser.newContext({ viewport: { width, height: width > 800 ? 900 : 844 }, locale: "uz-UZ" });
  const page = await context.newPage();
  const login = await page.request.post(`${BASE}/api/auth/login`, {
    data: { login: process.env.LOGIN, password: process.env.PASSWORD }, headers: { "Content-Type": "application/json" },
  });
  if (!login.ok()) throw new Error(`sign-in failed: ${login.status()}`);
  for (const route of routes) {
    const errors = [];
    const onConsole = (m) => { if (m.type() === "error" && !/style-src/.test(m.text())) errors.push(`console: ${m.text().slice(0, 160)}`); };
    const onResponse = (r) => { if (r.url().includes("/api/") && r.status() >= 500) errors.push(`api ${r.status()} ${r.url().replace(BASE, "")}`); };
    const onPageError = (e) => errors.push(`pageerror: ${String(e).slice(0, 160)}`);
    page.on("console", onConsole); page.on("response", onResponse); page.on("pageerror", onPageError);
    await page.goto(`${BASE}/hr${route === "/" ? "" : route}`, { waitUntil: "networkidle", timeout: 30000 }).catch((e) => errors.push(`goto: ${e}`));
    await page.waitForTimeout(600);
    const body = await page.locator("body").innerText().catch(() => "");
    if (/Application error|Something went wrong|Unexpected Application Error|Xatolik yuz berdi/i.test(body)) errors.push("error screen");
    const name = `${width}-${route.replace(/\//g, "_") || "_home"}.png`;
    await page.screenshot({ path: path.join(OUT, name), fullPage: false });
    page.off("console", onConsole); page.off("response", onResponse); page.off("pageerror", onPageError);
    report.push({ width, route, url: page.url().replace(BASE, ""), errors });
  }
  await context.close();
}
await browser.close();
fs.writeFileSync(path.join(OUT, "report.json"), JSON.stringify(report, null, 2));
const bad = report.filter((r) => r.errors.length);
console.log(`${report.length} pages, ${bad.length} with errors`);
for (const r of bad) console.log(`${r.width} ${r.route} → ${r.url}: ${r.errors.join(" | ")}`);
