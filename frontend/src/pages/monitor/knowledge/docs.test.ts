import { describe, expect, it } from "vitest";
import {
  cutPassage, DOC_LIMIT, extOf, groupDocs, highlightParts, modifiedIso, PASSAGE, readList, readSearch, tileClass,
  tileLabel, TYPE_ICON,
} from "./docs";
import { documents, found, list } from "./fixtures";

const marked = (text: string, query: string) => highlightParts(text, query).filter((p) => p.mark).map((p) => p.text);

describe("the Knowledge view's helpers", () => {
  it("takes a file's type from what follows its last dot, in small letters", () => {
    expect(extOf("Price list.PDF")).toBe(".pdf");
    expect(extOf("archive.tar.gz")).toBe(".gz");
    expect(extOf("README")).toBe("");
    expect(extOf("notes.v2 final")).toBe(".v2 final");
  });

  it("draws a tile per type: the six the agents read by name, anything else as FILE", () => {
    expect(Object.entries(TYPE_ICON)).toEqual([[".pdf", "PDF"], [".docx", "DOC"], [".xlsx", "XLS"], [".csv", "CSV"],
      [".md", "MD"], [".txt", "TXT"]]);
    expect(tileLabel(".docx")).toBe("DOC");
    expect(tileLabel(".doc")).toBe("FILE");
    expect(tileLabel("")).toBe("FILE");
    expect(tileLabel(".constructor")).toBe("FILE");
    expect(tileClass(".pdf")).toBe("doc-ico t-pdf");
    expect(tileClass("")).toBe("doc-ico t-");
    expect(tileClass(".v2 final")).toBe("doc-ico t-v2final");   // a name never adds a class of its own ("on")
    expect(tileClass(".x on")).toBe("doc-ico t-xon");
  });

  it("groups the files by who reads them: everyone first, then by department id, the server's order inside", () => {
    const groups = groupDocs(documents());
    expect(groups.map(([dept, files]) => [dept, files.map((f) => f.path)])).toEqual([
      ["", ["old/notes.doc", "price.csv"]],
      ["bi", ["bi/Plan.DOCX"]],
      ["fin", ["fin/budget.xlsx"]],
      ["hr", ["hr/empty.txt", "hr/rules.md"]],
      ["law", ["law/Mehnat kodeksi.pdf"]],
    ]);
    expect(groupDocs([])).toEqual([]);
  });

  it("turns a file's time (seconds) into ISO text, and nothing for what is no time", () => {
    expect(modifiedIso(1791450000.5)).toBe("2026-10-08T09:00:00.500Z");
    expect(modifiedIso(Number.NaN)).toBe("");
    expect(modifiedIso(1e13)).toBe("");                     // past what a date holds: no RangeError
  });

  it("cuts a passage at 600 characters, never through a character made of two parts", () => {
    expect(PASSAGE).toBe(600);
    expect(cutPassage("a".repeat(600))).toEqual({ text: "a".repeat(600), more: false });
    expect(cutPassage("a".repeat(601))).toEqual({ text: "a".repeat(600), more: true });
    expect(cutPassage(`${"a".repeat(599)}😀b`)).toEqual({ text: "a".repeat(599), more: true });
    expect(cutPassage(null)).toEqual({ text: "", more: false });
  });

  it("marks the searched words in the text itself, in any case, never words of two letters or fewer", () => {
    expect(highlightParts("Vacation: 21 days a year", "how | vacation | days")).toEqual([
      { text: "Vacation", mark: true }, { text: ": 21 ", mark: false }, { text: "days", mark: true },
      { text: " a year", mark: false },
    ]);
    expect(marked("A & B are &quot;ok&quot;", "amp | quot")).toEqual(["quot", "quot"]);   // the text's own words only
    expect(highlightParts("Tom & Jerry", "amp")).toEqual([{ text: "Tom & Jerry", mark: false }]);
    expect(marked("is it on", "is | it | on")).toEqual([]);
    expect(marked("today and the day", "day")).toEqual(["day", "day"]);   // as before: inside words too
    expect(marked("c++ (x) costs", "c++ | (x) | costs")).toEqual(["c++", "(x)", "costs"]);
    expect(highlightParts("plain", "")).toEqual([{ text: "plain", mark: false }]);
    expect(highlightParts("", "word")).toEqual([]);
  });

  it("refuses here what the server would refuse: over 20 MB", () => {
    expect(DOC_LIMIT).toBe(20 * 1024 * 1024);
  });

  it("takes the list only when it is one, with what is missing as none", () => {
    expect(readList(list())).toEqual(list());
    for (const odd of [{}, null, undefined, "<html>", [], 7, { documents: null }, { documents: {} }, { error: "x" }]) {
      expect(readList(odd)).toBeNull();
    }
    const [doc] = documents();
    expect(readList({ documents: [doc, null, 3, "x", [doc]], passages: "9", types: [".md", 2], departments: [null, { id: "hr", name: "HR" }] }))
      .toEqual({ documents: [doc], passages: 0, types: [".md"], departments: [{ id: "hr", name: "HR" }] });
    expect(readList({ documents: [] })).toEqual({ documents: [], passages: 0, types: [], departments: [] });
    expect(readList({ documents: [], passages: Infinity })?.passages).toBe(0);
  });

  it("takes a search's answer only when it has its results", () => {
    expect(readSearch(found())).toEqual({ query: found().query, results: found().results });
    expect(readSearch({ results: [] })).toEqual({ query: "", results: [] });
    expect(readSearch({ query: 3, results: [null, found().results[0]] })).toEqual({ query: "", results: [found().results[0]] });
    for (const odd of [{}, null, "x", { results: {} }, [found()]]) expect(readSearch(odd)).toBeNull();
  });
});
