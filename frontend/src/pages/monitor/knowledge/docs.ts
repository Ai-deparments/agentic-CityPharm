/* The Knowledge view's pure parts (monitor.js TYPE_ICON, renderKnowledge's grouping, highlight, the passage cut), and
   the checks of what the server answered before it is drawn. */
import type { KnowledgeDoc, KnowledgeList, KnowledgeSearch, SearchHit } from "./types";

const isObject = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null
  && !Array.isArray(value);
const objects = <T>(value: unknown): T[] => (Array.isArray(value) ? value.filter(isObject) as T[] : []);

/** The list as the server sends it, or null when the answer is not one (a 2xx page that is not JSON reads as {}, a
 *  JSON null as null): without a `documents` list it is not drawn. Departments and types default to none, the
 *  passages to 0, and an entry that is not an object is left out. The old page threw while drawing such an answer,
 *  which left the view as it was; here it would take the whole monitor down. */
export function readList(answer: unknown): KnowledgeList | null {
  if (!isObject(answer) || !Array.isArray(answer.documents)) return null;
  return {
    documents: objects<KnowledgeDoc>(answer.documents),
    passages: typeof answer.passages === "number" && Number.isFinite(answer.passages) ? answer.passages : 0,
    types: Array.isArray(answer.types) ? answer.types.filter((x): x is string => typeof x === "string") : [],
    departments: objects<KnowledgeList["departments"][number]>(answer.departments),
  };
}

/** What a search found, or null when the answer is not that (no `results` list). */
export function readSearch(answer: unknown): KnowledgeSearch | null {
  if (!isObject(answer) || !Array.isArray(answer.results)) return null;
  return {
    query: typeof answer.query === "string" ? answer.query : "",
    results: objects<SearchHit>(answer.results),
  };
}

/** The largest file the server takes (agentco/apps/pages/services/setup.py DOC_MB; the upload view's limit is DOC_MB * 2**20). */
export const DOC_MB = 20;
export const DOC_LIMIT = DOC_MB * 2 ** 20;

/** How much of a passage is shown (the server sends up to 1500 characters). */
export const PASSAGE = 600;

/** The tile of a file's type. */
export const TYPE_ICON: Record<string, string> = { ".pdf": "PDF", ".docx": "DOC", ".xlsx": "XLS", ".csv": "CSV", ".md": "MD", ".txt": "TXT" };

/** ".pdf" for "Price list.PDF", "" for a name without a dot. */
export function extOf(name: string): string {
  return (String(name).match(/\.[^.]+$/) || [""])[0].toLowerCase();
}

/** The tile's classes: "doc-ico t-pdf" (the CSS colours the six types; the others are grey). A space in what follows
 *  the last dot is left out, so a file's name never adds a class of its own ("notes.v2 final" → "t-v2final"). */
export function tileClass(ext: string): string {
  return `doc-ico t-${ext.slice(1).replace(/\s+/g, "")}`;
}

export function tileLabel(ext: string): string {
  return Object.hasOwn(TYPE_ICON, ext) ? TYPE_ICON[ext] : "FILE";
}

/** The files by who reads them: everyone's first, then by department id (the server's order inside each). */
export function groupDocs(docs: KnowledgeDoc[]): [string, KnowledgeDoc[]][] {
  const groups = new Map<string, KnowledgeDoc[]>();
  for (const f of docs) {
    const key = f.department || "";
    const list = groups.get(key);
    if (list) list.push(f);
    else groups.set(key, [f]);
  }
  return [...groups.entries()].sort((a, b) => (a[0] === "" ? -1 : b[0] === "" ? 1 : a[0].localeCompare(b[0])));
}

/** A file's modification time (epoch seconds) as ISO text, "" when it is not a time a date can hold. */
export function modifiedIso(seconds: number): string {
  const at = new Date(Number(seconds) * 1000);
  return Number.isNaN(at.getTime()) ? "" : at.toISOString();
}

/** The first PASSAGE characters of a passage, and whether there was more. A character made of two UTF-16 units is
 *  never cut in half. */
export function cutPassage(text: string | null | undefined): { text: string; more: boolean } {
  const all = String(text ?? "");
  if (all.length <= PASSAGE) return { text: all, more: false };
  let cut = all.slice(0, PASSAGE);
  if (/[\uD800-\uDBFF]$/.test(cut)) cut = cut.slice(0, -1);
  return { text: cut, more: true };
}

/** A passage in pieces, the searched words marked: every word of the server's query ("how | many | days") longer
 *  than two characters, wherever it appears, in any case. Built from the passage's own text (never from HTML), so
 *  "amp" or "quot" can no longer break what is shown. */
export function highlightParts(text: string, query: string | null | undefined): { text: string; mark: boolean }[] {
  const words = String(query || "").split("|").map((w) => w.trim()).filter((w) => w.length > 2);
  if (!words.length || !text) return text ? [{ text, mark: false }] : [];
  const re = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return text.split(re)
    .map((part, i) => ({ text: part, mark: i % 2 === 1 }))
    .filter((part) => part.text !== "");
}
