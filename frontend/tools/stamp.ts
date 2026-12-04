/* The built pages carry a fingerprint of the sources they were built from (build.json next to them).
   tests/test_frontend.py computes the same fingerprint from frontend/ and fails when a source changed without
   `npm run build`, so the pages a client's server gets are always the ones these sources make. Tests and
   documentation are not sources of the pages, and neither are hidden files (.DS_Store …). */
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import type { Plugin } from "vite";

function isSource(rel: string): boolean {
  const name = rel.split("/").pop() ?? "";
  return !name.startsWith(".") && name !== "README.md" && !/\.test\.tsx?$/.test(name) && !rel.startsWith("src/test/");
}

function walk(dir: string, out: string[]): string[] {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === "node_modules" || entry.name.startsWith(".")) continue;
    const path = join(dir, entry.name);
    if (entry.isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

/** sha256 over each source (sorted by path): its path, NUL, its bytes with CRLF read as LF, NUL. */
export function fingerprint(root: string): string {
  const hash = createHash("sha256");
  const files = walk(root, [])
    .map((path) => ({ path, rel: relative(root, path).split(sep).join("/") }))
    .filter((f) => isSource(f.rel))
    .sort((a, b) => (a.rel < b.rel ? -1 : a.rel > b.rel ? 1 : 0));
  for (const f of files) {
    const body = Buffer.from(readFileSync(f.path).toString("latin1").replace(/\r\n/g, "\n"), "latin1");
    hash.update(f.rel).update("\0").update(body).update("\0");
  }
  return hash.digest("hex");
}

export function stamp(root: string, outDir: string): Plugin {
  return {
    name: "agentco-stamp",
    apply: "build",
    closeBundle() {
      const note = "Built by `npm run build` in frontend/ from these sources; do not edit the files here.";
      writeFileSync(join(outDir, "build.json"), JSON.stringify({ sources: fingerprint(root), note }, null, 2) + "\n");
    },
  };
}
