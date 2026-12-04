// Finds user-facing English text still hardcoded in TSX/TS. Heuristic, read-only.
// Usage: node scripts/i18n-scan.mjs [src/features/employees] [--json]
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
const root = process.argv[2] && !process.argv[2].startsWith("--") ? process.argv[2] : "src";
const asJson = process.argv.includes("--json");
const walk = (p) => readdirSync(p).flatMap((n) => { const f = join(p, n); return statSync(f).isDirectory() ? walk(f) : /\.(tsx|ts)$/.test(f) && !/\.d\.ts$|\/i18n\/|seed|data\/people/.test(f) ? [f] : []; });
// Common English function words / UI words — a line counts as English if it has ≥2 of them, or a capitalised UI phrase of ≥2 words.
const EN = /\b(the|and|or|of|to|for|with|your|you|is|are|this|that|all|new|add|save|cancel|delete|edit|search|show|showing|entries|employee|employees|manage|date|name|status|type|select|upload|download|view|details|settings|notification|request|time|off|no|not|please|here|from|by|on|in|at|an|a)\b/gi;
const PHRASE = /\b[A-Z][a-z]+(?: [A-Za-z&'-]+){1,}\b/;
const attrs = /\b(placeholder|title|aria-label|label|description|subtitle|emptyTitle|emptyDescription|hint|tooltip|confirmLabel|cancelLabel|actionLabel|prefix|suffix|entityLabel|heading|caption|message)=\{?["'`]([^"'`]{3,})["'`]/g;
const jsxText = />\s*([^<>{}\n][^<>{}]*[A-Za-z]{3,}[^<>{}]*?)\s*</g;
const strCalls = /\b(toast\.(?:success|error|info|message|warning)|toast|throw new Error|new AuthError|alert)\(\s*["'`]([^"'`]{3,})["'`]/g;
const propDefaults = /\b(title|subtitle|label|placeholder|description|buttonLabel|emptyText|confirmLabel|cancelLabel|actionLabel|entityLabel)\s*=\s*["'`]([^"'`]{3,})["'`]/g;
const objLabels = /\b(label|title|description|placeholder|header|name|subtitle|hint|message|text|tooltip|caption|cta|empty)\s*:\s*["'`]([A-Z][^"'`]{2,})["'`]/g;
const looksEnglish = (s) => { const m = s.match(EN) ?? []; return m.length >= 2 || (PHRASE.test(s) && m.length >= 1) || /^[A-Z][a-z]+ [a-z]+/.test(s.trim()); };
const skip = (s) => /^[\s\d.,:%–—-]*$/.test(s) || /^[A-Z_]{2,}$/.test(s) || /^(px|rem|em|%)/.test(s) || /^\s*\{/.test(s) || /^(http|\/|#|@|\.|\$)/.test(s) || /^[a-z0-9-]+$/.test(s) || /^(id|key|className|href|to|path|src|alt|role|type|name|value|mode|variant|size|tone|side|align)$/.test(s);
const findings = [];
for (const f of walk(root)) {
  const lines = readFileSync(f, "utf8").split("\n");
  lines.forEach((line, i) => {
    if (/^\s*(\/\/|\*|\/\*)/.test(line)) return; // comments
    const hits = new Set();
    for (const re of [attrs, jsxText, strCalls, propDefaults, objLabels]) { re.lastIndex = 0; let m; while ((m = re.exec(line))) { const s = (m[2] ?? m[1] ?? "").trim(); if (s && !skip(s) && looksEnglish(s)) hits.add(s); } }
    if (hits.size) findings.push({ file: relative(process.cwd(), f), line: i + 1, text: [...hits].join(" | ").slice(0, 120) });
  });
}
const byFile = {}; for (const x of findings) byFile[x.file] = (byFile[x.file] ?? 0) + 1;
if (asJson) console.log(JSON.stringify({ total: findings.length, byFile, findings }, null, 1));
else { for (const x of findings) console.log(`${x.file}:${x.line}  ${x.text}`); console.log(`\n${findings.length} suspicious line(s) in ${Object.keys(byFile).length} file(s)`); }
