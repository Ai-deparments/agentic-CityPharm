import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Call } from "../../../test/server";
import { OWNER, renderMonitor, VIEWER } from "../../../test/monitor";
import { CHECK, hold, overview, products, sales, SALES_TABLE, stock } from "./fixtures";
import type { SheetsOverview } from "./types";

const SHEETS = "GET /api/data/sheets";
const reads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/data/sheets");
const sent = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.path === path);
const card = (label: string) => screen.getByText(label, { selector: ".sys-name b" }).closest("article")!;
const dialog = () => within(screen.getByRole("dialog"));
const go = (hash: string) => act(() => {
  window.history.pushState(null, "", `/${hash}`);
  window.dispatchEvent(new PopStateEvent("popstate"));
});

async function openSheets(answer: SheetsOverview | { status: number; body: unknown } = overview(), routes = {}, me = OWNER) {
  const body = "kinds" in answer ? { body: answer } : answer;
  const page = await renderMonitor("#sheets", { [SHEETS]: body, ...routes }, me);
  if ("kinds" in answer) await screen.findByText(/Sales, stock or prices kept in Excel/);
  return page;
}

describe("the Spreadsheets page", () => {
  it("reads the tables in the page's language and draws each kind as the server describes it", async () => {
    const { calls } = await openSheets();
    expect(reads(calls)).toHaveLength(1);
    expect(reads(calls)[0].url).toBe("/api/data/sheets?lang=en");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Spreadsheets");
    expect(document.getElementById("view-sheets")).not.toHaveAttribute("hidden");

    const s = card("Sales");                                 // a table in use
    expect(s).toHaveClass("sys", "sheet-card", "st-real");
    expect(s).toHaveAttribute("data-kind", "sales");
    expect(within(s).getByText("sales system (POS)", { selector: ".sys-name small" })).toBeInTheDocument();
    expect(within(s).getByText("In use")).toHaveClass("src", "real");
    expect(s.querySelector(".sheet-facts")).toHaveTextContent(
      "sales.xlsx · Sheet1 · 120 rows · 2026-09-01 — 2026-09-30 · 3 branches · 1 product · saved 5 min ago");
    expect(within(s).getByText("sales.xlsx", { selector: ".sheet-facts b" })).toBeInTheDocument();
    const warn = Array.from(s.querySelectorAll(".sheet-warn li")).map((li) => li.textContent);
    expect(warn).toEqual(["1 row left out (an empty or unreadable needed value, or a total line)",
      "Amount: 2 values not readable, first in row 14"]);
    expect(Array.from(s.querySelectorAll(".map-chip")).map((c) => c.textContent))
      .toEqual(["DateKun", "ProductTaom", "AmountTushum", "BranchFilial nomi"]);
    expect(within(s).queryByText(/Now answered by/)).toBeNull();
    expect(Array.from(s.querySelectorAll("footer.sys-actions button")).map((b) => b.textContent))
      .toEqual(["Upload a newer file", "Columns", "Check", "Stop using"]);
    expect(within(s).getByRole("button", { name: "Upload a newer file" })).toHaveClass("btn", "small", "primary");
    expect(s.querySelector(".sheet-out")).toBeEmptyDOMElement();

    const p = card("Products and prices");                  // an extra table, its main one set
    expect(p).toHaveClass("st-off");
    expect(within(p).getByText("Not set")).toHaveClass("src", "none");
    expect(within(p).getByText("A price list: the product and its price.")).toHaveClass("note");
    expect(within(p).getByText("Product *")).toHaveClass("key", "need");
    expect(within(p).getByText("Price")).toHaveClass("key");
    expect(within(p).getByText("Price")).not.toHaveClass("need");
    expect(within(p).getByRole("button", { name: "Use a spreadsheet" })).toBeEnabled();
    expect(within(p).getByRole("button", { name: "Use a spreadsheet" })).toHaveClass("primary");
    expect(within(p).queryByText(/Now answered by/)).toBeNull();      // only a main table says what answers now

    const st = card("Stock");                                // a main table answered by another system
    expect(within(st).getByText("Now answered by Iiko (restaurant POS) · demo data")).toHaveClass("note");

    const po = card("Purchase orders");                      // an extra table whose main one is not set
    expect(within(po).getByRole("button", { name: "Use a spreadsheet" })).toBeDisabled();
    expect(within(po).getByRole("button", { name: "Use a spreadsheet" })).not.toHaveClass("primary");
    expect(within(po).getByText("Adds to Stock: set Stock first.")).toHaveClass("note");

    const files = screen.getByRole("heading", { name: "Files in the sheets folder · 2" }).closest("section")!;
    const [csv, xlsx] = Array.from(files.querySelectorAll(".doc")) as HTMLElement[];
    expect(csv).toHaveAttribute("data-file", "old.csv");
    expect(within(csv).getByText("CSV")).toHaveClass("doc-ico", "t-csv");
    expect(csv.querySelector(".doc-name small")).toHaveTextContent("900 B · 3 d ago");
    expect(within(csv).getByText("not used")).toHaveClass("src", "none");
    expect(within(csv).getByRole("button", { name: "Delete" })).toHaveAttribute("title", "Delete");
    expect(within(xlsx).getByText("XLS")).toHaveClass("doc-ico", "t-xlsx");
    expect(xlsx.querySelector(".doc-name small")).toHaveTextContent("51 KB · 3 d ago");
    expect(within(xlsx).getByText("used for Sales")).toHaveClass("src", "real");
    expect(within(xlsx).queryByRole("button", { name: "Delete" })).toBeNull();
  });

  it("shows a saved table it cannot read in red, with the server's reason", async () => {
    await openSheets(overview(false, { kinds: [sales(), products(), stock(false, {
      table: { file: "stock.xlsx", sheet: "", columns: { product: "Tovar", quantity: "" } }, problem: "stock.xlsx is not in the sheets folder.",
    })] }));
    const st = card("Stock");
    expect(st).toHaveClass("st-keys");
    expect(within(st).getByText("Cannot be read")).toHaveClass("src", "err");
    expect(within(st).getByText("What is on hand: the product and its quantity.")).toHaveClass("note");
    expect(within(st).getByText("stock.xlsx is not in the sheets folder.").closest(".hint-box")).toHaveClass("bad");
    expect(Array.from(st.querySelectorAll(".map-chip")).map((c) => c.textContent)).toEqual(["ProductTovar", "On hand"]);
    expect(within(st).getByText("Now answered by Iiko (restaurant POS) · demo data")).toBeInTheDocument();
    expect(within(st).getByRole("button", { name: "Stop using" })).toBeInTheDocument();
  });

  it("shows a saved table not in use in orange, and no files panel when the folder is empty", async () => {
    await openSheets(overview(false, { files: [], kinds: [sales(false, { active: false, summary: { ...sales().summary!,
      skipped: 0, bad: {}, from: undefined, until: undefined, branches: undefined, products: undefined, sheet: "", rows: 1 } })] }));
    const s = card("Sales");
    expect(s).toHaveClass("st-demo");
    expect(within(s).getByText("Saved, not in use")).toHaveClass("src", "demo");
    expect(s.querySelector(".sheet-facts")).toHaveTextContent(/^sales\.xlsx · 1 row · saved 5 min ago$/);
    expect(s.querySelector(".sheet-warn")).toBeNull();
    expect(within(s).getByText("Now answered by Spreadsheets · real data")).toBeInTheDocument();
    expect(screen.queryByText(/Files in the sheets folder/)).toBeNull();
  });

  it("shows only what a person who may look (not change) sees: no buttons", async () => {
    await openSheets(overview(), {}, { ...VIEWER, permissions: ["monitor.view", "settings.view"] });
    expect(document.querySelector("#view-sheets .sys-actions")).toBeNull();
    expect(document.querySelector("#view-sheets [data-sheet-file]")).toBeNull();
    expect(card("Sales").querySelector(".sheet-facts")).toBeInTheDocument();
    expect(screen.getByText("Files in the sheets folder · 2")).toBeInTheDocument();
  });

  it("is not open to a person without the settings, who gets Live", async () => {
    const { calls } = await renderMonitor("#sheets", { [SHEETS]: { body: overview() } }, VIEWER);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Questions and answers");
    expect(reads(calls)).toHaveLength(0);
  });

  it("keeps the skeleton and shows the server's problem while the page cannot be read; another view does not show it", async () => {
    await openSheets({ status: 503, body: { error: "The database does not answer.", code: "db" } });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The monitor can’t read the company’s data right now");
    expect(alert).toHaveTextContent("The database does not answer.");
    expect(document.querySelector("#sheets-page .panel .sk.l1")).toBeInTheDocument();
    go("#live");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the skeleton until the first answer that works, which also takes the banner away", async () => {
    let n = 0;
    const { calls } = await openSheets({ status: 503, body: {} }, {
      [SHEETS]: () => (n++ === 0 ? { status: 503, body: { error: "The database does not answer.", code: "db" } } : { body: overview() }),
    });
    await screen.findByRole("alert");
    expect(document.querySelectorAll("#sheets-page .sk")).toHaveLength(3);
    go("#live");
    go("#sheets");
    expect(await screen.findByText("Sales", { selector: ".sys-name b" })).toBeInTheDocument();
    expect(document.querySelector("#sheets-page .sk")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(reads(calls)).toHaveLength(2);
  });

  it("sends someone whose session ended to sign in, without a banner", async () => {
    const { to } = await openSheets({ status: 401, body: { error: "Sign in first.", code: "auth.required" } });
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("reads the page again on every visit, and in the other language with the server's labels", async () => {
    const { calls } = await openSheets(overview(), {
      [SHEETS]: (call: Call) => ({ body: overview(call.url.includes("lang=uz")) }),
    });
    expect(reads(calls)).toHaveLength(1);
    await userEvent.click(within(document.getElementById("nav")!).getByRole("link", { name: /Spreadsheets/ }));
    expect(reads(calls)).toHaveLength(1);                    // the nav link of the view already open: nothing
    go("#live");
    go("#sheets");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));

    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    await waitFor(() => expect(reads(calls)).toHaveLength(3));
    expect(reads(calls)[2].url).toBe("/api/data/sheets?lang=uz");
    const s = card("Savdo");
    expect(within(s).getByText("Ishlatilmoqda")).toBeInTheDocument();
    expect(s.querySelector(".sheet-facts")).toHaveTextContent(
      "sales.xlsx · Sheet1 · 120 qator · 2026-09-01 — 2026-09-30 · 3 filial · 1 mahsulot · saqlangan 5 daqiqa oldin");
    expect(Array.from(s.querySelectorAll(".sheet-warn li")).map((li) => li.textContent)).toEqual([
      "1 qator chiqarib tashlandi (kerakli qiymat bo‘sh yoki o‘qilmadi, yoki jami qatori)",
      "Summa: 2 ta qiymat o‘qilmadi, birinchisi 14-qatorda"]);
    expect(within(card("Mahsulotlar va narxlar")).getByText("Mahsulot *")).toBeInTheDocument();
    expect(within(card("Xarid buyurtmalari")).getByText("Qoldiq ga qo‘shiladi: avval Qoldiq ni tanlang.")).toBeInTheDocument();
    expect(screen.getByText("sheets papkasidagi fayllar · 2")).toBeInTheDocument();
    expect(screen.getByText("Savdo uchun")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Jadvallar");
  });

  it("checks a saved table on its card, the way the agents ask", async () => {
    const { calls } = await openSheets(overview(), { "POST /api/data/sheets/check": { body: CHECK } });
    const release = hold("/api/data/sheets/check");
    const s = card("Sales");
    await userEvent.click(within(s).getByRole("button", { name: "Check" }));
    const out = s.querySelector(".sheet-out")!;
    expect(out).toHaveTextContent("Reading the file and asking the agents’ questions…");
    expect(out.querySelector(".check .typing")).toBeInTheDocument();
    await release();

    const check = sent(calls, "/api/data/sheets/check");
    expect(check).toHaveLength(1);
    expect(check[0].url).toBe("/api/data/sheets/check?lang=en");
    expect(check[0].body).toEqual({ kind: "sales", table: SALES_TABLE });
    expect(check[0].headers["x-csrf-token"]).toBe("csrf-1");
    expect(check[0].headers["content-type"]).toBe("application/json");

    await waitFor(() => expect(out.querySelector(".sheet-sum")).toHaveTextContent(/^Read 1 row · 1 branch$/));
    expect(out.querySelector(".sheet-sum")).toHaveClass("note");
    expect(Array.from(out.querySelectorAll(".sheet-warn li")).map((li) => li.textContent)).toEqual([
      "2 rows left out (an empty or unreadable needed value, or a total line)", "Date: 1 value not readable, in row 7"]);
    const box = out.querySelector(".check")!;
    expect(box).toHaveClass("good");
    expect(within(box as HTMLElement).getByText("Sales answered every question.").tagName).toBe("B");
    const rows = Array.from(box.querySelectorAll(".check-list li")) as HTMLElement[];
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveClass("ok-text");
    expect(rows[0]).toHaveTextContent("sales_summary 12 rows · 0.4 sFrom march.xlsx");
    expect(rows[0].querySelector(".check-note")).toHaveTextContent("From march.xlsx");
    expect(rows[1]).toHaveClass("muted");
    expect(rows[1]).toHaveTextContent("refund changes data: never called in a check");
    expect(rows[2]).toHaveClass("muted");
    expect(rows[2]).toHaveAttribute("title", "No stock table.");
    expect(rows[2]).toHaveTextContent("inventory not in your spreadsheets");
    const sample = box.querySelector("table.table.mini-table")!;
    expect(Array.from(sample.querySelectorAll("th")).map((th) => th.textContent)).toEqual(["date", "product", "revenue", "paid"]);
    expect(Array.from(sample.querySelectorAll("tbody tr")).map((tr) => tr.textContent))
      .toEqual(["2026-03-01Burger12500.5true", "2026-03-02Cola8000false", "2026-03-03Friestrue"]);
  });

  it("shows a failed check and a report with failed questions", async () => {
    let n = 0;
    await openSheets(overview(), { "POST /api/data/sheets/check": () => (n++ === 0
      ? { status: 400, body: { error: "Choose the column with Date: the agents' questions need it.", code: "sheet.field_needed" } }
      : { body: { summary: CHECK.summary, report: { ok: false, problem: "", name: "Sales", missing: ["SHEETS_X"], tools: [
        { capability: "pos", tool: "top_products", seconds: 1, ok: false, error: "the column is gone" },
        { capability: "pos", tool: null, ok: false, error: "the connector did not load" },
        { capability: "pos", tool: "sales_summary", seconds: 12.3, ok: true, rows: null, demo: true, sample: null },
      ] } } }) });
    const s = card("Sales");
    await userEvent.click(within(s).getByRole("button", { name: "Check" }));
    const out = s.querySelector(".sheet-out")!;
    await waitFor(() => expect(out.querySelector(".check.bad b")).toHaveTextContent(
      "Choose the column with Date: the agents' questions need it."));
    await userEvent.click(within(s).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(out.querySelector(".check.bad")).toHaveTextContent("2 questions failed."));
    const box = out.querySelector(".check.bad")!;
    expect(box.querySelector("p.bad-text")).toHaveTextContent("Fill in: SHEETS_X");
    const rows = Array.from(box.querySelectorAll(".check-list li"));
    expect(rows.map((li) => li.className)).toEqual(["bad-text", "bad-text", "ok-text"]);
    expect(rows[0]).toHaveTextContent("top_products the column is gone");
    expect(rows[1]).toHaveTextContent("pos the connector did not load");
    expect(rows[2]).toHaveTextContent("sales_summary 12 s demo data");
    expect(rows[2].querySelector(".mini.demo")).toHaveTextContent("demo data");
    expect(box.querySelector("table")).toBeNull();
  });

  it("a card's check result goes with the next reading of the page", async () => {
    await openSheets(overview(), { "POST /api/data/sheets/check": { body: CHECK } });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(card("Sales").querySelector(".sheet-out")).not.toBeEmptyDOMElement());
    go("#live");
    go("#sheets");
    await waitFor(() => expect(card("Sales").querySelector(".sheet-out")).toBeEmptyDOMElement());
  });

  it("stops using a main table after asking, and says so", async () => {
    const { calls } = await openSheets(overview(), { "POST /api/data/sheets/remove": { body: {
      message: "Sales no longer come from a spreadsheet: the agents get demo data until another system is chosen.", restarted: true } } });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Stop using" }));
    expect(screen.getByRole("dialog")).not.toHaveClass("wide");
    expect(dialog().getByRole("heading", { name: "Stop using the Sales spreadsheet?" })).toBeInTheDocument();
    expect(dialog().getByText(
      "The agents’ sales system (POS) questions go back to demo data until another system is chosen. The file stays.")).toHaveClass("lead");
    expect(dialog().getByRole("button", { name: "Stop using" })).toHaveClass("btn", "danger");
    await userEvent.click(dialog().getByRole("button", { name: "Stop using" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const remove = sent(calls, "/api/data/sheets/remove");
    expect(remove).toHaveLength(1);
    expect(remove[0].url).toBe("/api/data/sheets/remove?lang=en");
    expect(remove[0].body).toEqual({ kind: "sales" });
    expect(remove[0].headers["x-csrf-token"]).toBe("csrf-1");
    expect(screen.getByRole("status")).toHaveTextContent(
      "Sales no longer come from a spreadsheet: the agents get demo data until another system is chosen. The company was restarted to apply it.");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
  });

  it("stops an extra table with its own words, and shows a refusal in the dialog", async () => {
    const { calls } = await openSheets(overview(false, { kinds: [sales(), products(false, { table: { file: "prices.csv", sheet: "prices",
      columns: { product: "Nomi" } } })] }), {
      "POST /api/data/sheets/remove": { status: 503, body: { error: "The company could not be restarted.", code: "svc.restart" } } });
    await userEvent.click(within(card("Products and prices")).getByRole("button", { name: "Stop using" }));
    expect(dialog().getByText("Its data is no longer used. The file stays.")).toBeInTheDocument();
    await userEvent.click(dialog().getByRole("button", { name: "Stop using" }));
    expect(await dialog().findByRole("alert")).toHaveTextContent("The company could not be restarted.");
    expect(dialog().getByRole("button", { name: "Stop using" })).toBeEnabled();
    expect(reads(calls)).toHaveLength(1);
  });

  it("deletes an unused file after asking", async () => {
    let n = 0;
    const { calls } = await openSheets(overview(), { "POST /api/data/sheets/delete": () => (n++ === 0
      ? { status: 409, body: { error: "old.csv is used for Sales: stop using it there first.", code: "sheet.in_use" } }
      : { body: { message: "old.csv was deleted." } }) });
    const row = document.querySelector('[data-file="old.csv"]') as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Delete" }));
    expect(dialog().getByRole("heading", { name: "Delete old.csv?" })).toBeInTheDocument();
    expect(dialog().getByText("The file is removed from the server.")).toBeInTheDocument();
    await userEvent.click(dialog().getByRole("button", { name: "Delete" }));
    expect(await dialog().findByRole("alert")).toHaveTextContent("old.csv is used for Sales: stop using it there first.");
    await userEvent.click(dialog().getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const del = sent(calls, "/api/data/sheets/delete");
    expect(del.map((c) => c.body)).toEqual([{ file: "old.csv" }, { file: "old.csv" }]);
    expect(del[1].url).toBe("/api/data/sheets/delete?lang=en");
    expect(del[1].headers["x-csrf-token"]).toBe("csrf-1");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    expect(screen.getByRole("status")).toHaveTextContent("");
  });

  it("uploads a newer copy of a file in use, in place", async () => {
    const { calls } = await openSheets(overview(), { "POST /api/data/sheets/replace": { body: {
      message: "sales.xlsx was replaced with the newer one: the agents read it from their next question." } } });
    const release = hold("/api/data/sheets/replace");
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Upload a newer file" }));
    const input = document.getElementById("sheet-replace") as HTMLInputElement;
    expect(input).toHaveAttribute("accept", ".xlsx,.csv");
    expect(input.closest("#sheets-page")).toBeNull();
    await userEvent.upload(input, new File(["new bytes"], "sales oct.xlsx"));
    expect(screen.getByRole("status")).toHaveTextContent("Uploading sales oct.xlsx…");
    await release();
    const replace = sent(calls, "/api/data/sheets/replace");
    expect(replace).toHaveLength(1);
    expect(replace[0].url).toBe("/api/data/sheets/replace?lang=en&kind=sales&name=sales%20oct.xlsx");
    expect(replace[0].headers["content-type"]).toBe("application/octet-stream");
    expect(replace[0].headers["x-csrf-token"]).toBe("csrf-1");
    expect(replace[0].body).toEqual({ file: "sales oct.xlsx", size: 9 });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(
      "sales.xlsx was replaced with the newer one: the agents read it from their next question."));
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    expect(input.value).toBe("");
  });

  it("says why a newer file was refused, reads the page again, and refuses a file too large before sending it", async () => {
    const { calls } = await openSheets(overview(false, { max_mb: 1 }), { "POST /api/data/sheets/replace": { status: 400, body: {
      error: "sales.xlsx is a .xlsx file: upload a .xlsx file to replace it.", code: "sheet.same_type" } } });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Upload a newer file" }));
    const input = document.getElementById("sheet-replace") as HTMLInputElement;
    await userEvent.upload(input, new File(["a,b"], "sales.csv"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(
      "sales.xlsx is a .xlsx file: upload a .xlsx file to replace it."));
    await waitFor(() => expect(reads(calls)).toHaveLength(2));

    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Upload a newer file" }));
    await userEvent.upload(input, new File([new Uint8Array(1048577)], "big.xlsx"));
    expect(screen.getByRole("status")).toHaveTextContent("The file is too large (over 1 MB).");
    expect(sent(calls, "/api/data/sheets/replace")).toHaveLength(1);
  });
});
