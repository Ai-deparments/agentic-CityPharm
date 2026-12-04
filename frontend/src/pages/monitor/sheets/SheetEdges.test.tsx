/* The Spreadsheets page at its edges: what the server leaves loose, answers that come late or never, the dialog's
   steps that reset or keep a choice, and the page in Uzbek from the start. */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Call, Routes } from "../../../test/server";
import { renderMonitor } from "../../../test/monitor";
import { CHECK, cut, fresh, hold, MODIFIED, overview, preview, products, purchases, sales, SALES_TABLE, stock, UPDATED } from "./fixtures";
import type { SheetPreview, SheetsOverview } from "./types";

const SHEETS = "GET /api/data/sheets";
const reads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/data/sheets");
const sent = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.path === path);
const card = (label: string) => screen.getByText(label, { selector: ".sys-name b" }).closest("article")!;
const dialog = () => within(screen.getByRole("dialog"));
const byId = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const field = (label: string) => dialog().getByLabelText(new RegExp(`^${label}`)) as HTMLSelectElement;
const lines = (root: Element, selector: string) => Array.from(root.querySelectorAll(selector)).map((el) => el.textContent);
const go = (hash: string) => act(() => {
  window.history.pushState(null, "", `/${hash}`);
  window.dispatchEvent(new PopStateEvent("popstate"));
});
const NO_SERVER = "The server did not answer. Check the connection, then try again.";
const SAVED = "Sales now come from sales.xlsx: the agents use it from their next question.";
const SIGN_IN = { status: 401, body: { error: "Sign in first.", code: "auth.required" } };

async function openSheets(data: SheetsOverview, routes: Routes = {}, lead = /Sales, stock or prices kept in Excel/) {
  const page = await renderMonitor("#sheets", { [SHEETS]: { body: data }, ...routes });
  await screen.findByText(lead);
  return page;
}

/** Previews as the server makes them: of the file, the sheet and the header row asked for. */
function previews(p: SheetPreview = preview()) {
  return (call: Call) => {
    const body = call.body as { file: string; sheet: string; header_row: number | null };
    return { body: { ...p, file: body.file, sheet: body.sheet || p.sheet, header_row: body.header_row ?? p.header_row } };
  };
}

describe("the Spreadsheets page, at its edges", () => {
  it("draws what the server leaves loose as the old page did, with counts in the page's number format", async () => {
    await openSheets(overview(false, {                     // the same answer in either language
      kinds: [
        sales(false, {
          active: false,
          system: { id: "sheets", name: "Spreadsheets", mode: "off" },
          table: { file: "sales.xlsx", sheet: "Sheet1", columns: { date: "Kun", colour: "Rang", branch: "" } },
          summary: { ...sales().summary!, rows: 12000, skipped: 1234, bad: { revenue: 1500, colour: 1 }, first_bad: { revenue: 14, colour: 3 },
            from: undefined, until: undefined, branches: undefined, products: undefined, documents: 1, suppliers: 2 },
        }),
        stock(false, { system: { id: "iiko", name: "Iiko (restaurant POS)", mode: "weird" } }),
      ],
      files: [{ name: "REPORT.XLSX", size: 3 * 1048576 + 1, modified: MODIFIED, used_by: ["ghost"] }],
    }));

    const s = card("Sales");
    expect(s).toHaveClass("st-demo");
    expect(s.querySelector(".sheet-facts")!.textContent).toBe("sales.xlsx · Sheet1 · 12,000 rows · 1 order · 2 suppliers · saved 5 min ago");
    expect(lines(s, ".sheet-warn li")).toEqual(["1,234 rows left out (an empty or unreadable needed value, or a total line)",
      "Amount: 1,500 values not readable, first in row 14", "colour: 1 value not readable, in row 3"]);
    expect(s.querySelectorAll(".sheet-warn li svg.i.sm")).toHaveLength(3);
    expect(lines(s, ".map-chip")).toEqual(["DateKun", "colourRang", "Branch"]);   // an unknown field by its id; an empty column
    expect(s.querySelectorAll(".map-chip")[2].querySelector("b")).toBeEmptyDOMElement();
    expect(within(s).getByText("Now answered by Spreadsheets · off")).toHaveClass("note");
    expect(within(card("Stock")).getByText("Now answered by Iiko (restaurant POS) · demo data")).toBeInTheDocument();

    const row = document.querySelector('[data-file="REPORT.XLSX"]') as HTMLElement;
    expect(within(row).getByText("XLS")).toHaveClass("doc-ico", "t-xlsx");
    expect(row.querySelector(".doc-name small")).toHaveTextContent("3.0 MB · 3 d ago");
    expect(within(row).getByText("used for ghost")).toHaveClass("src", "real");
    expect(within(row).queryByRole("button")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));     // Uzbek numbers, no singular nouns
    await waitFor(() => expect(card("Sales").querySelector(".sheet-facts")!.textContent)
      .toBe("sales.xlsx · Sheet1 · 12 000 qator · 1 buyurtma · 2 ta’minotchi · saqlangan 5 daqiqa oldin"));
    expect(lines(card("Sales"), ".sheet-warn li")).toEqual([
      "1 234 qator chiqarib tashlandi (kerakli qiymat bo‘sh yoki o‘qilmadi, yoki jami qatori)",
      "Amount: 1 500 ta qiymat o‘qilmadi, birinchisi 14-qatorda", "colour: 1 ta qiymat o‘qilmadi, 3-qatorda"]);
    expect(within(card("Sales")).getByText("Hozir javob beradi: Spreadsheets · o‘chirilgan")).toBeInTheDocument();
    expect(within(card("Stock")).getByText("Hozir javob beradi: Iiko (restaurant POS) · demo ma’lumot")).toBeInTheDocument();
    expect(screen.getByText("ghost uchun")).toHaveClass("src", "real");
  });

  it("keeps the four buttons of an extra table saved before its main one was stopped, and replaces its file", async () => {
    const { calls } = await openSheets(overview(false, { kinds: [sales(), products(), stock(), purchases(false, {
      table: { file: "orders.xlsx", sheet: "Orders", columns: { document: "Raqam" } } })] }), {
      "POST /api/data/sheets/replace": { body: { message: "orders.xlsx was replaced with the newer one: the agents read it from their next question." } },
    });
    const po = card("Purchase orders");
    expect(po).toHaveClass("st-demo");
    expect(within(po).getByText("Saved, not in use")).toHaveClass("src", "demo");
    expect(within(po).getByText("Orders to suppliers, one row per product line.")).toHaveClass("note");
    expect(within(po).getByText("Adds to Stock: set Stock first.")).toHaveClass("note");
    expect(Array.from(po.querySelectorAll("footer.sys-actions button")).map((b) => [b.textContent, (b as HTMLButtonElement).disabled]))
      .toEqual([["Upload a newer file", false], ["Columns", false], ["Check", false], ["Stop using", false]]);

    await userEvent.click(within(po).getByRole("button", { name: "Upload a newer file" }));
    await userEvent.upload(byId<HTMLInputElement>("sheet-replace"), new File(["x"], "orders (2).xlsx"));
    await waitFor(() => expect(sent(calls, "/api/data/sheets/replace")).toHaveLength(1));
    expect(sent(calls, "/api/data/sheets/replace")[0].url).toBe("/api/data/sheets/replace?lang=en&kind=purchases&name=orders%20(2).xlsx");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("orders.xlsx was replaced with the newer one"));
  });

  it("shows only the last reading asked for: an older answer that comes late is dropped", async () => {
    const { calls } = await openSheets(overview(), { [SHEETS]: (call: Call) => ({ body: overview(call.url.includes("lang=uz")) }) });
    const release = hold("/api/data/sheets?");
    go("#live");
    go("#sheets");                                          // read again, in English: held
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));      // and in Uzbek: answered
    expect(await screen.findByText("Savdo", { selector: ".sys-name b" })).toBeInTheDocument();
    await release();                                        // the English answer, too late
    expect(screen.getByText("Savdo", { selector: ".sys-name b" })).toBeInTheDocument();
    expect(screen.queryByText("Sales", { selector: ".sys-name b" })).toBeNull();
    expect(reads(calls).map((c) => c.url)).toEqual(["/api/data/sheets?lang=en", "/api/data/sheets?lang=en", "/api/data/sheets?lang=uz"]);
  });

  it("reads the page in another language only when it is opened again", async () => {
    const { calls } = await openSheets(overview(), { [SHEETS]: (call: Call) => ({ body: overview(call.url.includes("lang=uz")) }) });
    go("#live");
    await userEvent.click(screen.getByRole("button", { name: "O‘zbekcha" }));
    expect(reads(calls)).toHaveLength(1);
    go("#sheets");
    expect(await screen.findByText("Savdo", { selector: ".sys-name b" })).toBeInTheDocument();
    expect(reads(calls).map((c) => c.url)).toEqual(["/api/data/sheets?lang=en", "/api/data/sheets?lang=uz"]);
  });

  it("shows the last check asked for on a card, not one that answers after it", async () => {
    let n = 0;
    const gone = "The file sales.xlsx is not in the company's sheets folder: upload it again.";
    const { calls } = await openSheets(overview(), { "POST /api/data/sheets/check": () => (n++ === 0 ? { body: CHECK }
      : { status: 400, body: { error: gone, code: "sheet.no_file" } }) });
    const release = hold("/api/data/sheets/check");
    const s = card("Sales");
    await userEvent.click(within(s).getByRole("button", { name: "Check" }));    // held
    expect(within(s).getByRole("button", { name: "Check" })).toBeEnabled();      // as before: it can be asked again
    await userEvent.click(within(s).getByRole("button", { name: "Check" }));
    const out = s.querySelector(".sheet-out")!;
    await waitFor(() => expect(out.querySelector(".check.bad b")).toHaveTextContent(gone));
    await release();
    expect(out.querySelector(".sheet-sum")).toBeNull();
    expect(out.querySelector(".check.bad b")).toHaveTextContent(gone);
    expect(sent(calls, "/api/data/sheets/check")).toHaveLength(2);
  });

  it("says only the server's sentence when the company was not restarted", async () => {
    const message = "Sales no longer come from a spreadsheet: the agents get demo data until another system is chosen.";
    await openSheets(overview(), { "POST /api/data/sheets/remove": { body: { message, restarted: false } } });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Stop using" }));
    await userEvent.click(dialog().getByRole("button", { name: "Stop using" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByRole("status").textContent).toBe(message);
  });

  it("says so in the page's language when the network fails under a newer file, and reads the page again", async () => {
    const { calls } = await openSheets(overview());
    cut("/api/data/sheets/replace");
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Upload a newer file" }));
    await userEvent.upload(byId<HTMLInputElement>("sheet-replace"), new File(["x"], "sales.xlsx"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(NO_SERVER));
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
  });

  it("asks and answers in Uzbek, with the server's labels", async () => {
    window.localStorage.setItem("agentco-lang", "uz");
    const { calls } = await openSheets(overview(true, { max_mb: 1 }), {}, /Savdo, qoldiq yoki narxlar Excelda yuritiladimi/);
    expect(reads(calls)[0].url).toBe("/api/data/sheets?lang=uz");
    const s = card("Savdo");
    expect(Array.from(s.querySelectorAll("footer button")).map((b) => b.textContent))
      .toEqual(["Yangi faylni yuklash", "Ustunlar", "Tekshirish", "Ishlatishni to‘xtatish"]);
    expect(within(card("Qoldiq")).getByText("Tanlanmagan")).toHaveClass("src", "none");
    expect(within(card("Qoldiq")).getByText("Hozir javob beradi: Iiko (restaurant POS) · demo ma’lumot")).toBeInTheDocument();
    expect(within(card("Mahsulotlar va narxlar")).getByRole("button", { name: "Jadvaldan foydalanish" })).toBeEnabled();

    await userEvent.click(within(s).getByRole("button", { name: "Ishlatishni to‘xtatish" }));
    expect(dialog().getByRole("heading", { name: "Savdo jadvalini ishlatish to‘xtatilsinmi?" })).toBeInTheDocument();
    expect(dialog().getByText(
      "Boshqa tizim tanlanguncha agentlarning savdo tizimi (POS) savollariga demo ma’lumot bilan javob beriladi. Fayl qoladi.")).toHaveClass("lead");
    await userEvent.click(dialog().getByRole("button", { name: "Bekor qilish" }));
    expect(screen.queryByRole("dialog")).toBeNull();

    const row = document.querySelector('[data-file="old.csv"]') as HTMLElement;
    expect(within(row).getByText("ishlatilmaydi")).toHaveClass("src", "none");
    await userEvent.click(within(row).getByRole("button", { name: "O‘chirish" }));
    expect(dialog().getByRole("heading", { name: "old.csv o‘chirilsinmi?" })).toBeInTheDocument();
    expect(dialog().getByText("Fayl serverdan o‘chiriladi.")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");

    await userEvent.click(within(s).getByRole("button", { name: "Yangi faylni yuklash" }));
    await userEvent.upload(byId<HTMLInputElement>("sheet-replace"), new File([new Uint8Array(1048577)], "savdo.xlsx"));
    expect(screen.getByRole("status")).toHaveTextContent("Fayl juda katta (1 MB dan ortiq).");
    expect(sent(calls, "/api/data/sheets/replace")).toHaveLength(0);
  });

  it("keeps the times up to date: when a table was saved, and each file's age", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ["setInterval", "clearInterval", "Date"] });
    try {
      await openSheets(overview(false, { files: [{ name: "old.csv", size: 900, modified: UPDATED - 60, used_by: [] }] }));
      const facts = () => card("Sales").querySelector(".sheet-facts")!.textContent;
      const age = () => document.querySelector('[data-file="old.csv"] .doc-name small')!.textContent;
      expect(facts()).toMatch(/· saved 5 min ago$/);
      expect(age()).toBe("900 B · 6 min ago");
      act(() => {
        vi.setSystemTime(Date.now() + 30 * 1000);         // and the 30 s of the tick: a minute later
        vi.advanceTimersByTime(30000);
      });
      expect(facts()).toMatch(/· saved 6 min ago$/);
      expect(age()).toBe("900 B · 7 min ago");
    } finally {
      vi.useRealTimers();
    }
  });

  it("sends someone whose session ended during a newer file's upload to sign in", async () => {
    const { calls, to } = await openSheets(overview(), { "POST /api/data/sheets/replace": SIGN_IN });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Upload a newer file" }));
    await userEvent.upload(byId<HTMLInputElement>("sheet-replace"), new File(["x"], "sales.xlsx"));
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
    expect(sent(calls, "/api/data/sheets/replace")).toHaveLength(1);
  });
});

describe("the spreadsheet dialog, at its edges", () => {
  it("says in step 1 why an upload was refused, and takes the same file again", async () => {
    let n = 0;
    const { calls } = await openSheets(fresh(), { "POST /api/data/sheets/upload": () => (n++ === 0
      ? { status: 400, body: { error: "march.xlsx: the file is damaged or not a spreadsheet.", code: "file.bad" } }
      : { body: { ...preview(), message: "march.xlsx is uploaded." } }) });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Use a spreadsheet" }));
    const file = new File(["data"], "march.xlsx");
    await userEvent.upload(byId<HTMLInputElement>("sheet-file"), file);
    await waitFor(() => expect(byId("sheet-status").querySelector("p.bad-text")).toHaveTextContent(
      "march.xlsx: the file is damaged or not a spreadsheet."));
    expect(byId("sheet-status").querySelector("p.bad-text svg.i.sm")).toBeInTheDocument();
    expect(byId("sheet-map")).toBeEmptyDOMElement();
    expect(byId("sheet-save")).toBeDisabled();
    expect(byId<HTMLInputElement>("sheet-file").value).toBe("");
    await userEvent.upload(byId<HTMLInputElement>("sheet-file"), file);        // the same file again: a new choice
    await waitFor(() => expect(byId("sheet-status").querySelector("p.ok-text")).toHaveTextContent("march.xlsx is uploaded."));
    expect(byId("sheet-status").querySelector("p.ok-text svg.i.sm")).toBeInTheDocument();
    expect(sent(calls, "/api/data/sheets/upload")).toHaveLength(2);
    expect(byId("sheet-existing")).toBeNull();               // no files when it opened: still no list of them
    expect(byId("sheet-save")).toBeEnabled();
  });

  it("says in the page's language when the network fails during an upload", async () => {
    await openSheets(fresh());
    cut("/api/data/sheets/upload");
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Use a spreadsheet" }));
    await userEvent.upload(byId<HTMLInputElement>("sheet-file"), new File(["data"], "march.xlsx"));
    await waitFor(() => expect(byId("sheet-status").querySelector("p.bad-text")).toHaveTextContent(NO_SERVER));
  });

  it("maps an extra table from a file already uploaded, with the server's guesses, and saves it", async () => {
    const prices = preview({ file: "old.csv", sheets: ["old"], sheet: "old", header_row: 1, headers: ["Nomi", "Narx", "Izoh"],
      rows: [["Burger", 25000, null]], total: 1, samples: { Nomi: ["Burger"], Narx: [25000] }, guess: { product: "Nomi" } });
    const { calls } = await openSheets(overview(), {
      "POST /api/data/sheets/preview": previews(prices),
      "POST /api/data/sheets/save": { body: { message: "Products and prices now come from old.csv too.", restarted: true } },
    });
    await userEvent.click(within(card("Products and prices")).getByRole("button", { name: "Use a spreadsheet" }));
    expect(dialog().getByRole("heading", { name: "Products and prices from a spreadsheet" })).toBeInTheDocument();
    const existing = byId<HTMLSelectElement>("sheet-existing");
    expect(existing.value).toBe("");
    expect(Array.from(existing.options).map((o) => o.textContent)).toEqual(["Choose…", "old.csv", "sales.xlsx"]);
    await userEvent.selectOptions(existing, "old.csv");
    await waitFor(() => expect(field("Product").value).toBe("Nomi"));
    expect(sent(calls, "/api/data/sheets/preview").map((c) => c.body)).toEqual([{ file: "old.csv", sheet: "", header_row: null, kind: "products" }]);
    expect(field("Price").value).toBe("");
    expect(dialog().queryByLabelText("Sheet")).toBeNull();          // one sheet: nothing to choose
    expect(dialog().getByText("The first rows · 1 row")).toBeInTheDocument();
    await userEvent.selectOptions(field("Price"), "Narx");
    expect(document.querySelector('[data-sample="price"]')).toHaveTextContent("e.g. 25000");
    await userEvent.click(byId("sheet-save"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent(calls, "/api/data/sheets/save")[0].body).toEqual({ kind: "products", table: { file: "old.csv", sheet: "old",
      columns: { product: "Nomi", price: "Narx" } } });
    expect(screen.getByRole("status")).toHaveTextContent(
      "Products and prices now come from old.csv too. The company was restarted to apply it.");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
  });

  it("keeps the saved columns of a CSV saved without a sheet's name", async () => {
    const { calls } = await openSheets(overview(false, { kinds: [sales(), products(false, {
      table: { file: "old.csv", columns: { product: "Nomi", price: "Narx" } } })] }), {
      "POST /api/data/sheets/preview": previews(preview({ file: "old.csv", sheets: ["old"], sheet: "old", header_row: 1,
        headers: ["Nomi", "Narx", "Izoh"], rows: [], total: 0, samples: {}, guess: { product: "Izoh" } })),
    });
    await userEvent.click(within(card("Products and prices")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(field("Price").value).toBe("Narx"));
    expect(field("Product").value).toBe("Nomi");                   // the saved column, not the server's guess
    expect(sent(calls, "/api/data/sheets/preview")[0].body).toEqual({ file: "old.csv", sheet: "", header_row: null, kind: "products" });
    expect(dialog().getByText("The first rows · 0 rows")).toBeInTheDocument();
    expect(byId("sheet-table").querySelectorAll("tbody tr")).toHaveLength(0);
  });

  it("uploads in the Columns dialog: the file chosen once in the list, the saved columns of that file and sheet, the header row found again", async () => {
    const { calls } = await openSheets(overview(), {
      "POST /api/data/sheets/preview": previews(),
      "POST /api/data/sheets/upload": { body: { ...preview({ file: "sales.xlsx", guess: { date: "Kun" } }), message: "sales.xlsx is uploaded." } },
      "POST /api/data/sheets/check": { body: CHECK },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(field("Amount").value).toBe("Tushum"));
    await userEvent.upload(byId<HTMLInputElement>("sheet-file"), new File(["new"], "sales.xlsx"));
    await waitFor(() => expect(byId("sheet-status")).toHaveTextContent("sales.xlsx is uploaded."));
    expect(sent(calls, "/api/data/sheets/upload")[0].url).toBe("/api/data/sheets/upload?lang=en&name=sales.xlsx&kind=sales");
    const existing = byId<HTMLSelectElement>("sheet-existing");
    expect(Array.from(existing.options).map((o) => o.value)).toEqual(["", "old.csv", "sales.xlsx"]);
    expect(existing.value).toBe("sales.xlsx");
    expect([field("Date").value, field("Product").value, field("Amount").value, field("Branch").value])
      .toEqual(["Kun", "Taom", "Tushum", "Filial nomi"]);
    await userEvent.click(byId("sheet-try"));
    await waitFor(() => expect(sent(calls, "/api/data/sheets/check")).toHaveLength(1));
    expect(sent(calls, "/api/data/sheets/check")[0].body).toEqual({ kind: "sales",
      table: { file: "sales.xlsx", sheet: "Sheet1", columns: SALES_TABLE.columns } });         // no header_row: found again
  });

  it("a header row chosen keeps the saved columns that row still has, and goes with Check and Save", async () => {
    const third = preview({ headers: ["Kun", "Taom", "Tushum", "Soni"], rows: [["2026-03-01", "Burger", 1, 2]], total: 1,
      samples: { Kun: ["2026-03-01"], Taom: ["Burger"], Tushum: [1], Soni: [2] } });
    const { calls } = await openSheets(overview(), {
      "POST /api/data/sheets/preview": (call: Call) => previews((call.body as { header_row: number | null }).header_row === 3 ? third : preview())(call),
      "POST /api/data/sheets/check": { body: CHECK },
      "POST /api/data/sheets/save": { body: { message: SAVED, restarted: false } },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(field("Branch").value).toBe("Filial nomi"));
    fireEvent.change(dialog().getByLabelText("Header row"), { target: { value: "3" } });
    await waitFor(() => expect(dialog().getByText("The first rows · 1 row")).toBeInTheDocument());
    expect((dialog().getByLabelText("Header row") as HTMLInputElement).value).toBe("3");
    expect([field("Date").value, field("Product").value, field("Amount").value, field("Quantity").value, field("Branch").value])
      .toEqual(["Kun", "Taom", "Tushum", "", ""]);           // the saved columns; "Filial nomi" is not in row 3
    const table = { file: "sales.xlsx", sheet: "Sheet1", columns: { date: "Kun", product: "Taom", revenue: "Tushum" }, header_row: 3 };
    await userEvent.click(byId("sheet-try"));
    await waitFor(() => expect(sent(calls, "/api/data/sheets/check")).toHaveLength(1));
    expect(sent(calls, "/api/data/sheets/check")[0].body).toEqual({ kind: "sales", table });
    await userEvent.click(byId("sheet-save"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent(calls, "/api/data/sheets/save")[0].body).toEqual({ kind: "sales", table });
    expect(screen.getByRole("status").textContent).toBe(SAVED);
  });

  it("lets Save run once at a time; a column changed meanwhile does not free it, a needed column cleared keeps it off", async () => {
    let n = 0;
    const { calls } = await openSheets(overview(), {
      "POST /api/data/sheets/preview": previews(),
      "POST /api/data/sheets/save": () => (n++ === 0
        ? { status: 409, body: { error: "This would not fit the company: pos is off.", code: "sheet.plan" } }
        : { body: { message: SAVED, restarted: false } }),
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-save")).toBeEnabled());
    const form = byId("sheet-save").closest("form")!;
    const release = hold("/api/data/sheets/save");
    await userEvent.click(byId("sheet-save"));
    expect(byId("sheet-save")).toBeDisabled();
    await userEvent.selectOptions(field("Quantity"), "(5)");
    expect(byId("sheet-save")).toBeDisabled();
    fireEvent.submit(form);                                  // Enter in a field while it runs: no second save
    expect(sent(calls, "/api/data/sheets/save")).toHaveLength(1);
    await release();
    expect(await dialog().findByRole("alert")).toHaveTextContent("This would not fit the company: pos is off.");
    expect(byId("sheet-save")).toBeEnabled();
    await userEvent.selectOptions(field("Amount"), "");
    expect(byId("sheet-save")).toBeDisabled();
    expect(byId("sheet-save")).toHaveAttribute("title", "Choose the columns marked “needed”.");
    fireEvent.submit(form);
    expect(sent(calls, "/api/data/sheets/save")).toHaveLength(1);
  });

  it("drops the answer of a check started before another preview", async () => {
    await openSheets(overview(), { "POST /api/data/sheets/preview": previews(), "POST /api/data/sheets/check": { body: CHECK } });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-try")).toBeEnabled());
    const release = hold("/api/data/sheets/check");
    await userEvent.click(byId("sheet-try"));
    expect(byId("sheet-result")).toHaveTextContent("Reading the file and asking the agents’ questions…");
    expect(byId("sheet-result").querySelector(".check .typing")).toBeInTheDocument();
    await userEvent.selectOptions(dialog().getByLabelText("Sheet"), "Totals");
    await waitFor(() => expect(byId("sheet-result")).toBeEmptyDOMElement());
    await release();
    expect(byId("sheet-result")).toBeEmptyDOMElement();
  });

  it("Columns of a file no longer there: says why in step 1, keeps Check and Save off, and another file can be chosen", async () => {
    const gone = "The file sales.xlsx is not in the company's sheets folder: upload it again.";
    await openSheets(overview(false, { files: [overview().files[0]] }), {
      "POST /api/data/sheets/preview": (call: Call) => ((call.body as { file: string }).file === "sales.xlsx"
        ? { status: 400, body: { error: gone, code: "sheet.no_file" } } : previews()(call)),
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-status").querySelector("p.bad-text")).toHaveTextContent(gone));
    expect(byId("sheet-map")).toBeEmptyDOMElement();
    for (const id of ["sheet-try", "sheet-save"]) {
      expect(byId(id)).toBeDisabled();
      expect(byId(id)).not.toHaveAttribute("title");
    }
    expect(byId<HTMLSelectElement>("sheet-existing").value).toBe("");     // "Choose…": the saved file is not in the list
    await userEvent.selectOptions(byId("sheet-existing"), "old.csv");
    await waitFor(() => expect(byId("sheet-table")).toBeInTheDocument());
    expect(byId("sheet-status")).toBeEmptyDOMElement();
  });

  it("speaks Uzbek from the start: its own words, the server's labels, and a file too large", async () => {
    window.localStorage.setItem("agentco-lang", "uz");
    const { calls } = await openSheets(overview(true, { max_mb: 1 }), { "POST /api/data/sheets/preview": previews() },
      /Savdo, qoldiq yoki narxlar Excelda yuritiladimi/);
    await userEvent.click(within(card("Savdo")).getByRole("button", { name: "Ustunlar" }));
    expect(dialog().getByRole("heading", { name: "Savdo jadvaldan" })).toBeInTheDocument();
    expect(dialog().getByText("Har bir sotuv uchun bitta qator.")).toHaveClass("lead");
    expect(dialog().getByRole("heading", { name: "1. Fayl" })).toBeInTheDocument();
    expect(byId("sheet-drop")).toHaveTextContent("Bu yerga .xlsx yoki .csv faylni tashlang yoki tanlang");
    expect(dialog().getByText(".xlsx yoki .csv fayl, 1 MB gacha.")).toHaveClass("hint");
    expect(dialog().getByLabelText("Yoki yuklangan fayl")).toBe(byId("sheet-existing"));
    expect(byId<HTMLSelectElement>("sheet-existing").options[0]).toHaveTextContent("Tanlang…");
    expect(Array.from(screen.getByRole("dialog").querySelectorAll(".actions button")).map((b) => b.textContent))
      .toEqual(["Bekor qilish", "Tekshirish", "Saqlash va ishlatish"]);

    await waitFor(() => expect(dialog().getByRole("heading", { name: "2. Qaysi ustun nima" })).toBeInTheDocument());
    expect(sent(calls, "/api/data/sheets/preview")[0].url).toBe("/api/data/sheets/preview?lang=uz");
    expect(dialog().getByLabelText("Varaq")).toBe(byId("sheet-pick"));
    expect(dialog().getByLabelText("Sarlavha qatori")).toBe(byId("sheet-header"));
    expect(field("Soni").options[0]).toHaveTextContent("— bu faylda yo‘q —");
    expect(field("Sana").closest("label")!.querySelector("em")).toHaveTextContent("kerak");
    expect(dialog().getByText("Birinchi qatorlar · 240 qator")).toHaveClass("section-title");
    expect(document.querySelector('[data-sample="product"]')).toHaveTextContent("masalan: Burger, Cola, Fries");
    await userEvent.selectOptions(field("Summa"), "");
    expect(byId("sheet-save")).toHaveAttribute("title", "“kerak” deb belgilangan ustunlarni tanlang.");

    fireEvent.drop(byId("sheet-drop"), { dataTransfer: { files: [new File([new Uint8Array(1048577)], "katta.xlsx")] } });
    expect(byId("sheet-status").querySelector("p.bad-text")).toHaveTextContent("Fayl juda katta (1 MB dan ortiq).");
    expect(sent(calls, "/api/data/sheets/upload")).toHaveLength(0);
  });

  it("sends someone whose session ended during an upload to sign in, once they close the dialog", async () => {
    const { calls, to } = await openSheets(fresh(), { "POST /api/data/sheets/upload": SIGN_IN });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Use a spreadsheet" }));
    await userEvent.upload(byId<HTMLInputElement>("sheet-file"), new File(["data"], "march.xlsx"));
    await waitFor(() => expect(sent(calls, "/api/data/sheets/upload")).toHaveLength(1));
    expect(to).not.toHaveBeenCalled();                      // the dialog says why first (the frame holds the redirect)
    await userEvent.click(dialog().getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(to).toHaveBeenCalledWith("/login?next=%2F"));
  });

  it("an upload in the dialog leaves the cards' checks, and one still running is shown; the next full reading takes them", async () => {
    let n = 0;
    const stockTable = { file: "stock.xlsx", sheet: "Qoldiq", columns: { product: "Nomi", quantity: "Soni" } };
    const data = (files: SheetsOverview["files"]) =>
      overview(false, { files, kinds: [sales(), products(), stock(false, { table: stockTable }), purchases()] });
    const { calls } = await openSheets(data([]), {
      [SHEETS]: () => ({ body: data(n++ === 0 ? [] : [{ name: "march.xlsx", size: 4, modified: MODIFIED, used_by: [] }]) }),
      "POST /api/data/sheets/check": { body: CHECK },
      "POST /api/data/sheets/upload": { body: { ...preview(), message: "march.xlsx is uploaded." } },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(card("Sales").querySelector(".sheet-out .sheet-sum")).toHaveTextContent("Read 1 row"));
    const release = hold("/api/data/sheets/check");
    await userEvent.click(within(card("Stock")).getByRole("button", { name: "Check" }));        // held
    expect(card("Stock").querySelector(".sheet-out .check .typing")).toBeInTheDocument();

    await userEvent.click(within(card("Products and prices")).getByRole("button", { name: "Use a spreadsheet" }));
    await userEvent.upload(byId<HTMLInputElement>("sheet-file"), new File(["data"], "march.xlsx"));
    await waitFor(() => expect(byId("sheet-status")).toHaveTextContent("march.xlsx is uploaded."));
    await waitFor(() => expect(reads(calls)).toHaveLength(2));          // the page read again, with the file
    await waitFor(() => expect(document.querySelector('[data-file="march.xlsx"] .doc-name small')).toHaveTextContent("4 B · 3 d ago"));
    await release();
    expect(card("Stock").querySelector(".sheet-out .sheet-sum")).toHaveTextContent("Read 1 row");   // the late answer
    expect(card("Sales").querySelector(".sheet-out .sheet-sum")).toHaveTextContent("Read 1 row");   // still there

    await userEvent.click(dialog().getByRole("button", { name: "Cancel" }));
    go("#live");
    go("#sheets");                                          // a reading that draws the cards afresh
    await waitFor(() => expect(reads(calls)).toHaveLength(3));
    await waitFor(() => expect(card("Sales").querySelector(".sheet-out")).toBeEmptyDOMElement());
    expect(card("Stock").querySelector(".sheet-out")).toBeEmptyDOMElement();
  });

  it("lists a file just uploaded at once, and in the next dialog, even when the page cannot be read again", async () => {
    let n = 0;
    const { calls } = await openSheets(fresh(), {
      [SHEETS]: () => (n++ === 0 ? { body: fresh() } : { status: 500, body: { error: "the server could not answer" } }),
      "POST /api/data/sheets/upload": { body: { ...preview(), message: "march.xlsx is uploaded." } },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Use a spreadsheet" }));
    expect(byId("sheet-existing")).toBeNull();               // no files yet
    await userEvent.upload(byId<HTMLInputElement>("sheet-file"), new File(["data"], "march.xlsx"));
    await waitFor(() => expect(byId("sheet-status")).toHaveTextContent("march.xlsx is uploaded."));
    expect(screen.getByText("Files in the sheets folder · 1")).toBeInTheDocument();
    expect(document.querySelector('[data-file="march.xlsx"] .doc-name small')).toHaveTextContent("4 B · just now");
    await waitFor(() => expect(reads(calls)).toHaveLength(2));          // read again: refused
    await waitFor(() => expect(screen.getByText("the server could not answer")).toBeInTheDocument());

    await userEvent.click(dialog().getByRole("button", { name: "Cancel" }));
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Use a spreadsheet" }));
    expect(Array.from(byId<HTMLSelectElement>("sheet-existing").options).map((o) => o.value)).toEqual(["", "march.xlsx"]);
    expect(screen.getByText("Files in the sheets folder · 1")).toBeInTheDocument();
  });

  it("draws the cards afresh after an upload when that reading stands in for a language switch not yet answered", async () => {
    const { calls } = await openSheets(overview(), {
      [SHEETS]: (call: Call) => ({ body: overview(call.url.includes("lang=uz")) }),
      "POST /api/data/sheets/check": { body: CHECK },
      "POST /api/data/sheets/upload": { body: { ...preview(), message: "march.xlsx yuklandi." } },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(card("Sales").querySelector(".sheet-out .sheet-sum")).not.toBeNull());
    await userEvent.click(within(card("Products and prices")).getByRole("button", { name: "Use a spreadsheet" }));
    const release = hold("/api/data/sheets?");
    await act(async () => {
      screen.getByRole("button", { name: "O‘zbekcha" }).click();
    });
    await waitFor(() => expect(reads(calls)).toHaveLength(2));          // in Uzbek: held
    await userEvent.upload(byId<HTMLInputElement>("sheet-file"), new File(["data"], "march.xlsx"));
    await waitFor(() => expect(reads(calls)).toHaveLength(3));          // after the upload: answered
    expect(await screen.findByText("Savdo", { selector: ".sys-name b" })).toBeInTheDocument();
    expect(card("Savdo").querySelector(".sheet-out")).toBeEmptyDOMElement();   // as the language switch would have
    await release();
    expect(card("Savdo").querySelector(".sheet-out")).toBeEmptyDOMElement();
  });

  it("Enter in the header row: the row the mapping was read with saves as before; another row, or one whose reading failed, is read first", async () => {
    let fail = false;
    const { calls } = await openSheets(overview(), {
      "POST /api/data/sheets/preview": (call: Call) => (fail
        ? { status: 400, body: { error: "Row 7 of sales.xlsx is empty.", code: "sheet.unreadable" } } : previews()(call)),
      "POST /api/data/sheets/save": { status: 409, body: { error: "This would not fit the company: pos is off.", code: "sheet.plan" } },
    });
    const asked = () => sent(calls, "/api/data/sheets/preview").map((c) => (c.body as { header_row: number | null }).header_row);
    const header = () => dialog().getByLabelText("Header row") as HTMLInputElement;
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-save")).toBeEnabled());

    fail = true;
    await userEvent.clear(header());
    await userEvent.type(header(), "7{Enter}");
    await waitFor(() => expect(byId("sheet-status")).toHaveTextContent("Row 7 of sales.xlsx is empty."));
    expect(asked()).toEqual([2, 7]);
    await userEvent.keyboard("{Enter}");                      // the reading failed: asked again, not saved
    await waitFor(() => expect(asked()).toEqual([2, 7, 7]));
    fail = false;
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(header().value).toBe("7"));
    await waitFor(() => expect(byId("sheet-status")).toBeEmptyDOMElement());
    expect(asked()).toEqual([2, 7, 7, 7]);
    expect(sent(calls, "/api/data/sheets/save")).toHaveLength(0);

    await userEvent.click(header());
    await userEvent.keyboard("{Enter}");                      // the row read: Enter saves, with that row
    await waitFor(() => expect(sent(calls, "/api/data/sheets/save")).toHaveLength(1));
    expect(sent(calls, "/api/data/sheets/save")[0].body).toEqual({ kind: "sales", table: { ...SALES_TABLE, header_row: 7 } });
    expect(asked()).toEqual([2, 7, 7, 7]);
  });

  it("says the company was restarted in the language the page has when the save answers", async () => {
    await openSheets(overview(), {
      [SHEETS]: (call: Call) => ({ body: overview(call.url.includes("lang=uz")) }),
      "POST /api/data/sheets/preview": previews(),
      "POST /api/data/sheets/save": { body: { message: SAVED, restarted: true } },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-save")).toBeEnabled());
    const release = hold("/api/data/sheets/save");
    await userEvent.click(byId("sheet-save"));
    await act(async () => {
      screen.getByRole("button", { name: "O‘zbekcha" }).click();
    });
    await waitFor(() => expect(dialog().getByRole("heading", { name: "Savdo jadvaldan" })).toBeInTheDocument());
    await release();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByRole("status").textContent).toBe(`${SAVED} Qo‘llash uchun kompaniya qayta ishga tushirildi.`);
  });
});
