import { render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { MonitorContext, type Monitor } from "../context";
import { makeFormat } from "../format";
import { texts } from "../texts";
import { CheckOutput, CheckReport, sampleRows } from "./CheckReport";
import { REPORT } from "./fixtures";
import type { CheckReportData } from "./types";

/** The Spreadsheets page's report as its types describe it (sheets/types.ts): plain strings for mode and problem. */
type SheetReport = { connector?: string; mode?: string; ok: boolean; problem?: string; missing?: string[]; name: string;
  tools?: CheckReportData["tools"] };

/** Only what the report reads of the page: its texts and formats. */
function inPage(node: ReactNode, lang: "en" | "uz" = "en") {
  const t = texts[lang];
  const monitor = { lang, t, f: makeFormat(lang, t, null, Date.now) } as unknown as Monitor;
  return render(<MonitorContext.Provider value={monitor}>{node}</MonitorContext.Provider>);
}

describe("a check's report", () => {
  it("says how each question went, and shows the first rows answered", () => {
    const { container } = inPage(<CheckReport report={REPORT} />);
    const box = container.querySelector(".check")!;
    expect(box).toHaveClass("check", "bad");
    expect(box.querySelector(":scope > b")).toHaveTextContent(/^1 questions failed\.$/);      // the old words, no singular
    const rows = Array.from(box.querySelectorAll(".check-list li"));
    expect(rows.map((li) => li.className)).toEqual(["ok-text", "ok-text", "muted", "muted", "bad-text"]);
    expect(rows[0]).toHaveTextContent("documents 12 rows · 1.2 sonly the last 30 days");
    expect(rows[0].querySelector("small.check-note")).toHaveTextContent("only the last 30 days");
    expect(rows[1]).toHaveTextContent("counterparties 0.5 s demo data");
    expect(rows[1].querySelector("span.mini.demo")).toHaveTextContent("demo data");
    expect(rows[2]).toHaveTextContent("sign_document changes data: never called in a check");
    expect(rows[3]).toHaveTextContent("contracts not in your spreadsheets");          // as before, for every system
    expect(rows[3]).toHaveAttribute("title", "no contracts table");
    expect(rows[4]).toHaveTextContent("acts HTTP 500 from Didox");
    expect(rows[4].querySelector("code")).toHaveTextContent("acts");
    // the first answer with rows: its columns that are values (not lists), three rows, nothing for null
    const table = within(box.querySelector("table.table.mini-table") as HTMLElement);
    expect(table.getAllByRole("columnheader").map((th) => th.textContent)).toEqual(["number", "sum", "buyer"]);
    expect(table.getAllByRole("row").slice(1).map((tr) => tr.textContent)).toEqual(["A-11200", "A-250.5Oqtepa", "A-30Evos"]);
    expect(box.querySelector(".scroll-x > table")).not.toBeNull();
  });

  it("says a system answered every question, with no table when the answer has no rows", () => {
    const report: CheckReportData = { ok: true, name: "Didox", tools: [
      { capability: "edo", tool: "documents", ok: true, seconds: 12, rows: 0, demo: false, sample: { total: 0 } },
    ] };
    const { container } = inPage(<CheckReport report={report} />);
    expect(container.querySelector(".check")).toHaveClass("good");
    expect(screen.getByText("Didox answered every question.").tagName).toBe("B");
    expect(container.querySelector("li")).toHaveTextContent("documents 0 rows · 12 s");
    expect(container.querySelector("table")).toBeNull();
  });

  it("names the brand a question was asked for, and the keys the system checked itself", () => {
    const report: CheckReportData = { ok: false, name: "Instagram", tools: [
      { capability: "social", tool: "post_stats", brand: "Nova", ok: true, seconds: 1, rows: 3 },
      { capability: "social", tool: "comments", brand: "Zenit", ok: false, error: "Meta refused the token" },
      { capability: "keys", tool: "AMOCRM_ANSWER_FIELD", probe: true, ok: true, note: "the contact field «AI javob»" },
      { capability: "keys", tool: "AMOCRM_ANSWER_BOT", probe: true, ok: null, note: "proven by the first answer" },
      { capability: "keys", tool: "AMOCRM_HOOK_KEY", probe: true, ok: false, error: "no webhook calls /webhook/amocrm" },
    ] };
    const { container } = inPage(<CheckReport report={report} />);
    const rows = Array.from(container.querySelectorAll(".check-list li"));
    expect(rows.map((li) => li.className)).toEqual(["ok-text", "bad-text", "ok-text", "muted", "bad-text"]);
    expect(rows[0].querySelector("span.mini")).toHaveTextContent("Nova");
    expect(rows[1]).toHaveTextContent("comments Zenit Meta refused the token");
    expect(rows[2]).toHaveTextContent("AMOCRM_ANSWER_FIELD the contact field «AI javob»");
    expect(rows[3]).toHaveTextContent("AMOCRM_ANSWER_BOT proven by the first answer");
    expect(rows[4]).toHaveTextContent("AMOCRM_HOOK_KEY no webhook calls /webhook/amocrm");
  });

  it("names the keys to fill in, without a heading", () => {
    const { container } = inPage(<CheckReport report={{ ok: false, problem: "missing", tools: [], missing: ["A_KEY", "B_KEY"], name: "Iiko" }} />);
    expect(container.querySelector(".check.bad")!.innerHTML).toBe('<p class="bad-text">Fill in: A_KEY, B_KEY</p>');
  });

  it("shows an empty red box for a system that cannot be asked (as before)", () => {
    const { container } = inPage(<CheckReport report={{ ok: false, problem: "unknown", tools: [], name: "Metricool" }} />);
    expect(container.querySelector(".check.bad")!.innerHTML).toBe("");
  });

  it("says a question without data is not in the spreadsheets, whatever the system, as the old page did", () => {
    const skipped: CheckReportData["tools"] = [
      { capability: "stock", tool: "stock_levels", ok: null, unavailable: true, seconds: 0, error: "The stock table is not chosen." },
      { capability: "pos", tool: "sales_summary", ok: true, seconds: 0.2, rows: 1, demo: false, sample: { rows: [{ day: "2026-10-08" }] } },
    ];
    const { container } = inPage(<CheckReport report={{ connector: "sheets", ok: true, name: "Spreadsheets", tools: skipped }} />);
    expect(container.querySelector("li.muted")).toHaveTextContent("stock_levels not in your spreadsheets");
    expect(container.querySelector("li.muted > svg.i.sm")).not.toBeNull();
    expect(container.querySelector("li.ok-text")).toHaveTextContent(/^sales_summary 1 rows · 0\.2 s$/);   // no singular, as before
    const uz = inPage(<CheckReport report={{ connector: "lexuz", ok: true, name: "Lex.uz", tools: [skipped![0]] }} />, "uz");
    expect(uz.container.querySelector("li.muted")).toHaveTextContent("stock_levels jadvallaringizda yo‘q");
    expect(uz.container.querySelector(".check.good > b")).toHaveTextContent("Lex.uz barcha savollarga javob berdi.");
  });

  it("takes the Spreadsheets page's report as it is (one report for both pages)", () => {
    const sheetReport: SheetReport = { connector: "sheets", mode: "real", ok: false, problem: "", name: "Stock",
      tools: [{ capability: "stock", tool: "stock_levels", ok: false, seconds: 0.1, error: "column qty is empty" }] };
    const { container } = inPage(<CheckReport report={sheetReport} />);
    expect(container.querySelector(".check.bad > b")).toHaveTextContent(/^1 questions failed\.$/);
    expect(container.querySelector("li.bad-text")).toHaveTextContent("stock_levels column qty is empty");
  });

  it("names a failed load by its capability", () => {
    const { container } = inPage(<CheckReport report={{ ok: false, name: "X", tools: [{ capability: "pos", tool: null, ok: false, error: "no module named x" }] }} />);
    expect(container.querySelector("li.bad-text")).toHaveTextContent("pos no module named x");
  });

  it("asks, then answers, in the page's language", () => {
    const { container, rerender } = inPage(<CheckOutput state={{ kind: "busy", name: "Iiko" }} />, "uz");
    expect(container.querySelector(".check > .typing")!.children).toHaveLength(3);
    expect(container.querySelector(".check")).toHaveTextContent("Iikodan so‘ralmoqda…");
    rerender(
      <MonitorContext.Provider value={{ lang: "uz", t: texts.uz, f: makeFormat("uz", texts.uz, null, Date.now) } as unknown as Monitor}>
        <CheckOutput state={{ kind: "error", message: "Tizim 120 soniya ichida javob bermadi." }} />
      </MonitorContext.Provider>,
    );
    expect(container.querySelector(".check.bad > b")).toHaveTextContent("Tizim 120 soniya ichida javob bermadi.");
  });
});

describe("the rows of an answer", () => {
  it("takes the first list of rows, its plain columns (six at most) and three rows", () => {
    const row = { a: 1, b: "x", c: null, d: { nested: true }, e: [1], f: true, g: 2, h: 3, i: 4 };
    expect(sampleRows({ count: 3, rows: [row, row, row, row] })).toEqual({ cols: ["a", "b", "c", "f", "g", "h"], rows: [row, row, row] });
  });

  it("finds nothing in an answer that is itself a list, or has no list of rows", () => {
    expect(sampleRows([{ a: 1 }])).toBeNull();
    expect(sampleRows({ names: ["a", "b"] })).toBeNull();
    expect(sampleRows({ empty: [] })).toBeNull();
    expect(sampleRows("text")).toBeNull();
    expect(sampleRows(null)).toBeNull();
  });

  it("passes over a list whose first row is null (the old page threw on it)", () => {
    expect(sampleRows({ broken: [null, { a: 1 }], good: [{ b: 2 }] })).toEqual({ cols: ["b"], rows: [{ b: 2 }] });
  });

  it("gives a list of lists index columns, as before", () => {
    expect(sampleRows({ grid: [["x", "y"]] })).toEqual({ cols: ["0", "1"], rows: [["x", "y"]] });
  });

  it("prints a later row's list or object as text, and an empty cell for a missing row", () => {
    const { container } = inPage(
      <CheckReport report={{ ok: true, name: "S", tools: [{ capability: "c", tool: "t", ok: true, seconds: 1, rows: 3,
        sample: { rows: [{ a: 1, b: 2 }, { a: [1, 2], b: { x: 1 } }, null] } }] }} />,
    );
    const cells = Array.from(container.querySelectorAll("tbody tr")).map((tr) => Array.from(tr.children).map((td) => td.textContent));
    expect(cells).toEqual([["1", "2"], ["1,2", "[object Object]"], ["", ""]]);
  });
});
