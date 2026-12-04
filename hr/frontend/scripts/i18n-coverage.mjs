// Localization coverage table: dictionary keys per module + remaining suspicious English lines (via i18n-scan).
// Usage: node scripts/i18n-coverage.mjs  (prints Markdown)
import { execSync } from "node:child_process";
import { readFileSync, readdirSync } from "node:fs";
const dictDir = "src/i18n/uz";
const map = { common: null, shell: "src/app", components: "src/components", auth: "src/features/auth", onboarding: "src/features/onboarding", home: "src/features/home", employees: "src/features/employees", attendance: "src/features/attendance", "time-off": "src/features/time-off", payroll: "src/features/payroll", payslip: "src/features/payslip", recruitment: "src/features/recruitment", documents: "src/features/documents", checklists: "src/features/checklists", settings: "src/features/settings", news: "src/features/news", notifications: "src/features/notifications", messages: "src/features/messages", reports: "src/features/reports", "help-center": "src/features/help-center" };
const rows = []; let totalKeys = 0, totalSus = 0;
for (const f of readdirSync(dictDir).filter((n) => n.endsWith(".ts") && n !== "index.ts")) {
  const mod = f.replace(".ts", ""); const src = readFileSync(`${dictDir}/${f}`, "utf8");
  const keys = (src.match(/^\s*"[^"]+":\s*"/gm) ?? []).length; totalKeys += keys;
  const dir = map[mod]; let sus = "—";
  if (dir) { const out = execSync(`node scripts/i18n-scan.mjs ${dir} --json`, { encoding: "utf8" }); sus = JSON.parse(out).total; totalSus += sus; }
  rows.push({ mod, keys, dir: dir ?? "(shared vocabulary)", sus });
}
console.log("| Module | Dictionary keys | Source dir | Suspicious English lines (scan) |\n|---|---|---|---|");
for (const r of rows.sort((a, b) => a.mod.localeCompare(b.mod))) console.log(`| ${r.mod} | ${r.keys} | \`${r.dir}\` | ${r.sus} |`);
console.log(`| **Total** | **${totalKeys}** | | **${totalSus}** |`);
