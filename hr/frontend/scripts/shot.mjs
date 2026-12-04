// Visual QA helper. Usage: node scripts/shot.mjs <route> <out.png> [--w 1440] [--h 1024] [--full] [--anon] [--wait 900] [--click "css"]... [--hover "css"]
// Screenshots a route of the running server (QA_BASE, default the dev server http://127.0.0.1:5190) with the installed Google Chrome.
import { chromium } from "playwright-core";
import { mkdirSync } from "node:fs";
import { dirname } from "node:path";

const args = process.argv.slice(2);
const route = args[0] ?? "/";
const out = args[1] ?? ".qa/shot.png";
const opt = (name, fallback) => { const i = args.indexOf(`--${name}`); return i === -1 ? fallback : args[i + 1]; };
const all = (name) => args.flatMap((a, i) => (a === `--${name}` ? [args[i + 1]] : []));
const flag = (name) => args.includes(`--${name}`);
const base = process.env.QA_BASE ?? "http://127.0.0.1:5190";

mkdirSync(dirname(out), { recursive: true });
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const context = await browser.newContext({ viewport: { width: Number(opt("w", 1440)), height: Number(opt("h", 1024)) }, deviceScaleFactor: 1 });
  // Signed-in shots: the session is the server's cookie — sign in once on the stand (/login) and pass QA_COOKIE
  // ("name=value") to reuse it; --anon skips it.
  if (!flag("anon") && process.env.QA_COOKIE) {
    const [name, ...rest] = process.env.QA_COOKIE.split("=");
    await context.addCookies([{ name, value: rest.join("="), url: base }]);
  }
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });
  await page.goto(base + route, { waitUntil: "networkidle", timeout: 30000 });
  await page.waitForTimeout(Number(opt("wait", 900)));
  for (const sel of all("click")) { await page.locator(sel).first().click({ timeout: 5000 }); await page.waitForTimeout(500); }
  for (const sel of all("hover")) { await page.locator(sel).first().hover({ timeout: 5000 }); await page.waitForTimeout(300); }
  await page.screenshot({ path: out, fullPage: flag("full") });
  console.log(JSON.stringify({ route, out, errors: errors.slice(0, 8) }));
} finally {
  await browser.close();
}
