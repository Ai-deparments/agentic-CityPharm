import { act, createEvent, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Call } from "../../../test/server";
import { renderMonitor } from "../../../test/monitor";
import { CHECK, fresh, hold, MODIFIED, overview, preview, SALES_TABLE } from "./fixtures";
import type { SheetPreview, SheetsOverview } from "./types";

const SHEETS = "GET /api/data/sheets";
const reads = (calls: Call[]) => calls.filter((c) => c.method === "GET" && c.path === "/api/data/sheets");
const sent = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.path === path);
const card = (label: string) => screen.getByText(label, { selector: ".sys-name b" }).closest("article")!;
const dialog = () => within(screen.getByRole("dialog"));
const byId = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const field = (label: string) => dialog().getByLabelText(new RegExp(`^${label}`)) as HTMLSelectElement;
const UPLOADED = { ...preview(), message: "march.xlsx is uploaded." };

/** A drag event that carries `types` (jsdom has no DataTransfer), dispatched on `on`; whether the page cancelled it. */
function drag(on: Element, type: "dragover" | "drop", types: string[]): boolean {
  const event = new Event(type, { bubbles: true, cancelable: true });
  Object.defineProperty(event, "dataTransfer", { value: { types, files: [], dropEffect: "move" } });
  on.dispatchEvent(event);
  return event.defaultPrevented;
}

/** A drag leaving `from` for `to` (jsdom's events take no relatedTarget of their own). */
function leave(from: Element, to: Element) {
  const event = createEvent.dragLeave(from);
  Object.defineProperty(event, "relatedTarget", { value: to });
  fireEvent(from, event);
}

async function openSheets(data: SheetsOverview, routes = {}) {
  const page = await renderMonitor("#sheets", { [SHEETS]: { body: data }, ...routes });
  await screen.findByText(/Sales, stock or prices kept in Excel/);
  return page;
}

/** The preview answers: the file and sheet asked for, else `p`. */
function previews(p: SheetPreview = preview()) {
  return (call: Call) => {
    const body = call.body as { file: string; sheet: string };
    return { body: { ...p, file: body.file, sheet: body.sheet || p.sheet } };
  };
}

describe("the spreadsheet dialog", () => {
  it("maps a new file: uploads it, guesses the columns, checks it and saves it", async () => {
    let uploaded = false;
    const { calls } = await openSheets(fresh(), {
      [SHEETS]: () => ({ body: uploaded ? fresh({ files: [{ name: "march.xlsx", size: 4, modified: MODIFIED, used_by: [] }] }) : fresh() }),
      "POST /api/data/sheets/upload": () => {
        uploaded = true;
        return { body: UPLOADED };
      },
      "POST /api/data/sheets/check": { body: CHECK },
      "POST /api/data/sheets/save": { body: { message: "Sales now come from march.xlsx: the agents use it from their next question.",
        restarted: true } },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Use a spreadsheet" }));
    expect(screen.getByRole("dialog")).toHaveClass("modal", "wide");
    expect(dialog().getByRole("heading", { name: "Sales from a spreadsheet" })).toBeInTheDocument();
    expect(dialog().getByText("One row per sale: the date, the product and the amount.")).toHaveClass("lead");
    expect(dialog().getByRole("heading", { name: "1. The file" }).tagName).toBe("H4");
    const drop = byId("sheet-drop");
    expect(drop).toHaveClass("drop", "compact");
    expect(drop).toHaveTextContent("Drop an .xlsx or .csv file here, or choose one");
    expect(byId("sheet-file")).toHaveAttribute("accept", ".xlsx,.csv");
    expect(byId("sheet-file")).toHaveAttribute("hidden");
    expect(dialog().getByText("An .xlsx or .csv file, up to 20 MB.")).toHaveClass("hint");
    expect(byId("sheet-existing")).toBeNull();               // no files yet: no list of them
    expect(byId("sheet-status")).toBeEmptyDOMElement();
    expect(byId("sheet-map")).toBeEmptyDOMElement();
    expect(byId("sheet-result")).toBeEmptyDOMElement();
    expect(byId("sheet-try")).toBeDisabled();
    expect(byId("sheet-save")).toBeDisabled();
    expect(byId("sheet-save")).not.toHaveAttribute("title");
    await waitFor(() => expect(drop).toHaveFocus());

    const release = hold("/api/data/sheets/upload");
    await userEvent.upload(byId<HTMLInputElement>("sheet-file"), new File(["data"], "march.xlsx"));
    expect(byId("sheet-status")).toHaveTextContent("Uploading march.xlsx…");
    expect(byId("sheet-status").querySelector("p.note .typing")).toBeInTheDocument();
    await release();
    const upload = sent(calls, "/api/data/sheets/upload");
    expect(upload).toHaveLength(1);
    expect(upload[0].url).toBe("/api/data/sheets/upload?lang=en&name=march.xlsx&kind=sales");
    expect(upload[0].headers["content-type"]).toBe("application/octet-stream");
    expect(upload[0].headers["x-csrf-token"]).toBe("csrf-1");
    expect(upload[0].body).toEqual({ file: "march.xlsx", size: 4 });
    expect(byId<HTMLInputElement>("sheet-file").value).toBe("");

    await waitFor(() => expect(byId("sheet-status").querySelector("p.ok-text")).toHaveTextContent("march.xlsx is uploaded."));
    expect(dialog().getByRole("heading", { name: "2. Which column is which" })).toBeInTheDocument();
    expect((dialog().getByLabelText("Sheet") as HTMLSelectElement).value).toBe("Sheet1");
    expect(Array.from((dialog().getByLabelText("Sheet") as HTMLSelectElement).options).map((o) => o.value)).toEqual(["Sheet1", "Totals"]);
    expect((dialog().getByLabelText("Header row") as HTMLInputElement).value).toBe("2");
    expect(field("Date").value).toBe("Kun");
    expect(field("Product").value).toBe("Taom");
    expect(field("Amount").value).toBe("Tushum");
    expect(field("Quantity").value).toBe("");
    expect(field("Branch").value).toBe("Filial nomi");
    expect(Array.from(field("Quantity").options).map((o) => o.textContent))
      .toEqual(["— not in this file —", "Kun", "Taom", "Tushum", "Filial nomi", "(5)"]);
    expect(field("Date").closest("label")).toHaveTextContent("Date needed");
    expect(field("Date").closest("label")!.querySelector("em")).toHaveTextContent("needed");
    expect(field("Quantity").closest("label")!.querySelector("em")).toBeNull();
    const hint = (id: string) => document.querySelector(`[data-sample="${id}"]`);
    expect(hint("date")).toHaveTextContent("e.g. 2026-03-01, 2026-03-02");
    expect(hint("revenue")).toHaveTextContent("e.g. 12500.5, 8000");
    expect(hint("quantity")).toHaveTextContent(/^$/);
    expect(dialog().getByText("The first rows · 240 rows")).toHaveClass("section-title");
    const table = byId("sheet-table");
    expect(table).toHaveClass("table", "mini-table", "sheet-table");
    expect(Array.from(table.querySelectorAll("th")).map((th) => [th.textContent, th.className]))
      .toEqual([["Kun", "on"], ["Taom", "on"], ["Tushum", "on"], ["Filial nomi", "on"], ["(5)", ""]]);
    const body = Array.from(table.querySelectorAll("tbody tr"));
    expect(body).toHaveLength(5);                            // of the 6 the server sends
    expect(Array.from(body[1].querySelectorAll("td")).map((td) => td.textContent)).toEqual(["2026-03-02", "Cola", "8000", "Yunusobod", "true"]);
    expect(body[0].querySelector('td[data-col="(5)"]')).toHaveTextContent(/^$/);
    expect(byId("sheet-try")).toBeEnabled();
    expect(byId("sheet-save")).toBeEnabled();
    await waitFor(() => expect(reads(calls)).toHaveLength(2));       // the page lists the new file at once
    await waitFor(() => expect(screen.getByText("Files in the sheets folder · 1")).toBeInTheDocument());

    await userEvent.click(byId("sheet-try"));
    await waitFor(() => expect(byId("sheet-result").querySelector(".sheet-sum")).toHaveTextContent("Read 1 row · 1 branch"));
    expect(sent(calls, "/api/data/sheets/check")[0].body).toEqual({ kind: "sales", table: { file: "march.xlsx", sheet: "Sheet1",
      columns: { date: "Kun", product: "Taom", revenue: "Tushum", branch: "Filial nomi" } } });
    expect(sent(calls, "/api/data/sheets/check")[0].url).toBe("/api/data/sheets/check?lang=en");

    await userEvent.selectOptions(field("Quantity"), "(5)");
    expect(hint("quantity")).toHaveTextContent("e.g. true");
    expect(table.querySelector('th[data-col="(5)"]')).toHaveClass("on");
    expect(byId("sheet-result")).not.toBeEmptyDOMElement();   // a check stays until the next preview

    await userEvent.click(byId("sheet-save"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const save = sent(calls, "/api/data/sheets/save");
    expect(save).toHaveLength(1);
    expect(save[0].url).toBe("/api/data/sheets/save?lang=en");
    expect(save[0].headers["x-csrf-token"]).toBe("csrf-1");
    expect(save[0].body).toEqual({ kind: "sales", table: { file: "march.xlsx", sheet: "Sheet1",
      columns: { date: "Kun", product: "Taom", revenue: "Tushum", quantity: "(5)", branch: "Filial nomi" } } });
    expect(screen.getByRole("status")).toHaveTextContent(
      "Sales now come from march.xlsx: the agents use it from their next question. The company was restarted to apply it.");
    await waitFor(() => expect(reads(calls)).toHaveLength(3));
  });

  it("Columns reads the saved file with its sheet and header row, keeps the saved columns, and reads again on each choice", async () => {
    const { calls } = await openSheets(overview(), {
      "POST /api/data/sheets/preview": previews(preview({ guess: { date: "Kun" } })),
      "POST /api/data/sheets/check": { body: CHECK },
      "POST /api/data/sheets/save": { body: { message: "Sales now come from old.csv.", restarted: false } },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(field("Amount").value).toBe("Tushum"));
    const asked = () => sent(calls, "/api/data/sheets/preview").map((c) => c.body);
    const checked = () => sent(calls, "/api/data/sheets/check").map((c) => c.body);
    expect(asked()).toEqual([{ file: "sales.xlsx", sheet: "Sheet1", header_row: 2, kind: "sales" }]);
    expect(sent(calls, "/api/data/sheets/preview")[0].url).toBe("/api/data/sheets/preview?lang=en");
    expect(sent(calls, "/api/data/sheets/preview")[0].headers["x-csrf-token"]).toBe("csrf-1");
    const existing = byId<HTMLSelectElement>("sheet-existing");
    expect(existing.value).toBe("sales.xlsx");
    expect(Array.from(existing.options).map((o) => o.textContent)).toEqual(["Choose…", "old.csv", "sales.xlsx"]);
    expect(dialog().getByLabelText("Or a file already uploaded")).toBe(existing);
    expect([field("Date").value, field("Product").value, field("Quantity").value, field("Branch").value])
      .toEqual(["Kun", "Taom", "", "Filial nomi"]);

    await userEvent.click(byId("sheet-try"));                // the saved header row goes with it
    await waitFor(() => expect(sent(calls, "/api/data/sheets/check")).toHaveLength(1));
    expect(sent(calls, "/api/data/sheets/check")[0].body).toEqual({ kind: "sales", table: SALES_TABLE });

    const header = dialog().getByLabelText("Header row") as HTMLInputElement;
    await userEvent.clear(header);
    await userEvent.type(header, "3{Enter}");               // Enter reads the file again, and never saves
    await waitFor(() => expect(asked()).toHaveLength(2));
    expect(asked()[1]).toEqual({ file: "sales.xlsx", sheet: "Sheet1", header_row: 3, kind: "sales" });
    expect(sent(calls, "/api/data/sheets/save")).toHaveLength(0);
    await waitFor(() => expect(byId("sheet-result")).toBeEmptyDOMElement());    // a new preview: the old check goes
    fireEvent.change(dialog().getByLabelText("Header row"), { target: { value: "45" } });
    await waitFor(() => expect(asked()).toHaveLength(3));
    expect(asked()[2]).toEqual({ file: "sales.xlsx", sheet: "Sheet1", header_row: 30, kind: "sales" });

    await userEvent.selectOptions(dialog().getByLabelText("Sheet"), "Totals");
    await waitFor(() => expect(asked()).toHaveLength(4));
    expect(asked()[3]).toEqual({ file: "sales.xlsx", sheet: "Totals", header_row: null, kind: "sales" });
    await waitFor(() => expect((dialog().getByLabelText("Sheet") as HTMLSelectElement).value).toBe("Totals"));
    expect(field("Amount").value).toBe("");                  // another sheet: the server's guesses, not the saved columns
    expect(field("Date").value).toBe("Kun");
    expect(byId("sheet-save")).toBeDisabled();
    expect(byId("sheet-save")).toHaveAttribute("title", "Choose the columns marked “needed”.");
    expect(byId("sheet-try")).toHaveAttribute("title", "Choose the columns marked “needed”.");
    await userEvent.selectOptions(field("Amount"), "Tushum");
    await userEvent.selectOptions(field("Product"), "Taom");
    await userEvent.click(byId("sheet-try"));                // another sheet: its header row is found again (not 30)
    await waitFor(() => expect(checked()).toHaveLength(2));
    expect(checked()[1]).toEqual({ kind: "sales", table: { file: "sales.xlsx", sheet: "Totals",
      columns: { date: "Kun", product: "Taom", revenue: "Tushum" } } });

    fireEvent.change(dialog().getByLabelText("Header row"), { target: { value: "4" } });
    await waitFor(() => expect(asked()).toHaveLength(5));
    expect(asked()[4]).toEqual({ file: "sales.xlsx", sheet: "Totals", header_row: 4, kind: "sales" });
    await userEvent.selectOptions(existing, "");             // "Choose…" reads nothing
    expect(asked()).toHaveLength(5);
    await userEvent.selectOptions(existing, "old.csv");
    await waitFor(() => expect(asked()).toHaveLength(6));
    expect(asked()[5]).toEqual({ file: "old.csv", sheet: "", header_row: null, kind: "sales" });

    await waitFor(() => expect(field("Amount").value).toBe(""));
    await userEvent.selectOptions(field("Amount"), "Tushum");
    await userEvent.selectOptions(field("Product"), "Taom");
    expect(byId("sheet-save")).toBeEnabled();
    expect(byId("sheet-save")).not.toHaveAttribute("title");
    const table = { file: "old.csv", sheet: "Sheet1", columns: { date: "Kun", product: "Taom", revenue: "Tushum" } };
    await userEvent.click(byId("sheet-try"));                // another file: its header row is found again (not 4)
    await waitFor(() => expect(checked()).toHaveLength(3));
    expect(checked()[2]).toEqual({ kind: "sales", table });
    await userEvent.click(byId("sheet-save"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent(calls, "/api/data/sheets/save").map((c) => c.body)).toEqual([{ kind: "sales", table }]);
  });

  it("says in step 1 why a file cannot be read; a preview that works takes it away", async () => {
    const { calls } = await openSheets(overview(), {
      "POST /api/data/sheets/preview": (call: Call) => ((call.body as { sheet: string }).sheet === "Totals"
        ? { status: 400, body: { error: "sales.xlsx has no sheet 'Totals'. Its sheets: Sheet1.", code: "sheet.no_sheet" } }
        : previews()(call)),
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-table")).toBeInTheDocument());
    await userEvent.selectOptions(dialog().getByLabelText("Sheet"), "Totals");
    await waitFor(() => expect(byId("sheet-status").querySelector("p.bad-text")).toHaveTextContent(
      "sales.xlsx has no sheet 'Totals'. Its sheets: Sheet1."));
    expect(byId("sheet-table")).toBeInTheDocument();         // the mapping before stays
    await userEvent.selectOptions(byId("sheet-existing"), "old.csv");
    await waitFor(() => expect(byId("sheet-status")).toBeEmptyDOMElement());
    expect(sent(calls, "/api/data/sheets/preview")).toHaveLength(3);
  });

  it("shows the server's refusal of a save at the top of the dialog, and keeps it open", async () => {
    await openSheets(overview(), {
      "POST /api/data/sheets/preview": previews(),
      "POST /api/data/sheets/save": { status: 409, body: { error: "This would not fit the company: pos is off.", code: "sheet.plan" } },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-save")).toBeEnabled());
    expect(screen.getByRole("dialog").querySelector(".banner.bad.modal-error")).toHaveAttribute("hidden");
    await userEvent.click(byId("sheet-save"));
    expect(await dialog().findByRole("alert")).toHaveTextContent("This would not fit the company: pos is off.");
    expect(byId("sheet-save")).toBeEnabled();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("shows a check that failed in the dialog", async () => {
    await openSheets(overview(), {
      "POST /api/data/sheets/preview": previews(),
      "POST /api/data/sheets/check": { status: 504, body: { error: "The system did not answer within 120 seconds.", code: "data.check_slow" } },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-try")).toBeEnabled());
    await userEvent.click(byId("sheet-try"));
    await waitFor(() => expect(byId("sheet-result").querySelector(".check.bad b")).toHaveTextContent(
      "The system did not answer within 120 seconds."));
  });

  it("takes a dropped file, and refuses one too large before sending it", async () => {
    let uploaded = false;
    const listed = { name: "march.xlsx", size: 1, modified: MODIFIED, used_by: [] };
    const { calls } = await openSheets(overview(false, { max_mb: 1 }), {
      [SHEETS]: () => ({ body: overview(false, { max_mb: 1, files: uploaded ? [listed, ...overview().files] : overview().files }) }),
      "POST /api/data/sheets/upload": () => {
        uploaded = true;
        return { body: UPLOADED };
      },
    });
    await userEvent.click(within(card("Products and prices")).getByRole("button", { name: "Use a spreadsheet" }));
    const drop = byId("sheet-drop");
    fireEvent.dragOver(drop);
    expect(drop).toHaveClass("over");
    leave(drop, drop.querySelector("span")!);               // into the zone's own text: still over it
    expect(drop).toHaveClass("over");
    leave(drop, document.body);
    expect(drop).not.toHaveClass("over");

    fireEvent.drop(drop, { dataTransfer: { files: [new File([new Uint8Array(1048577)], "big.xlsx")] } });
    expect(byId("sheet-status").querySelector("p.bad-text")).toHaveTextContent("The file is too large (over 1 MB).");
    expect(sent(calls, "/api/data/sheets/upload")).toHaveLength(0);

    fireEvent.drop(drop, { dataTransfer: { files: [new File(["x"], "prices.csv")] } });
    await waitFor(() => expect(sent(calls, "/api/data/sheets/upload")).toHaveLength(1));
    expect(sent(calls, "/api/data/sheets/upload")[0].url).toBe("/api/data/sheets/upload?lang=en&name=prices.csv&kind=products");
    await waitFor(() => expect(byId<HTMLSelectElement>("sheet-existing").value).toBe("march.xlsx"));
    const order = () => Array.from(byId<HTMLSelectElement>("sheet-existing").options).map((o) => o.value);
    expect(order()).toEqual(["", "march.xlsx", "old.csv", "sales.xlsx"]);     // by name, as the server lists them
    await waitFor(() => expect(reads(calls)).toHaveLength(2));
    expect(order()).toEqual(["", "march.xlsx", "old.csv", "sales.xlsx"]);

    // A file dragged beside the zone does not leave the page; text and links still drop where they did.
    expect(drag(screen.getByRole("dialog"), "dragover", ["Files"])).toBe(true);
    expect(drag(screen.getByRole("dialog"), "drop", ["Files"])).toBe(true);
    expect(drag(document.body, "drop", ["Files"])).toBe(true);
    expect(drag(byId("sheet-header"), "dragover", ["text/plain"])).toBe(false);
    expect(drag(byId("sheet-header"), "drop", ["text/plain"])).toBe(false);
    expect(drag(screen.getByRole("dialog"), "drop", ["text/uri-list", "text/plain"])).toBe(false);

    await userEvent.click(dialog().getByRole("button", { name: "Cancel" }));   // closed: the page is as it was
    expect(drag(document.body, "dragover", ["Files"])).toBe(false);
    expect(drag(document.body, "drop", ["Files"])).toBe(false);
  });

  it("shows only the last preview asked for, and nothing from a dialog already closed", async () => {
    const { calls } = await openSheets(overview(), { "POST /api/data/sheets/preview": previews() });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-table")).toBeInTheDocument());
    const release = hold("/api/data/sheets/preview");
    await userEvent.selectOptions(dialog().getByLabelText("Sheet"), "Totals");      // held
    await userEvent.selectOptions(byId("sheet-existing"), "old.csv");               // answered
    await waitFor(() => expect(sent(calls, "/api/data/sheets/preview")).toHaveLength(3));
    await waitFor(() => expect((dialog().getByLabelText("Sheet") as HTMLSelectElement).value).toBe("Sheet1"));
    await release();
    expect((dialog().getByLabelText("Sheet") as HTMLSelectElement).value).toBe("Sheet1");   // not "Totals"

    const late = hold("/api/data/sheets/preview");
    await userEvent.selectOptions(byId("sheet-existing"), "sales.xlsx");          // held, then the dialog closes
    await userEvent.click(dialog().getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await userEvent.click(within(card("Products and prices")).getByRole("button", { name: "Use a spreadsheet" }));
    await late();
    expect(dialog().getByRole("heading", { name: "Products and prices from a spreadsheet" })).toBeInTheDocument();
    expect(byId("sheet-map")).toBeEmptyDOMElement();
    expect(byId("sheet-status")).toBeEmptyDOMElement();
  });

  it("lets the keyboard choose a file: the drop zone has the focus, and Enter opens the chooser", async () => {
    await openSheets(overview());
    await userEvent.click(within(card("Products and prices")).getByRole("button", { name: "Use a spreadsheet" }));
    const drop = byId("sheet-drop");
    await waitFor(() => expect(drop).toHaveFocus());
    let chooser = 0;
    byId("sheet-file").addEventListener("click", () => { chooser += 1; });
    await userEvent.keyboard("{Enter}");
    expect(chooser).toBe(1);
    await userEvent.keyboard(" ");
    expect(chooser).toBe(2);
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(within(card("Products and prices")).getByRole("button", { name: "Use a spreadsheet" })).toHaveFocus();
  });

  it("follows a language switch while open: its words, and the server's labels once the page has them", async () => {
    const { calls } = await openSheets(overview(), {
      [SHEETS]: (call: Call) => ({ body: overview(call.url.includes("lang=uz")) }),
      "POST /api/data/sheets/preview": previews(),
      "POST /api/data/sheets/check": { body: CHECK },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(byId("sheet-table")).toBeInTheDocument());
    await act(async () => {
      screen.getByRole("button", { name: "O‘zbekcha" }).click();
    });
    await waitFor(() => expect(dialog().getByRole("heading", { name: "Savdo jadvaldan" })).toBeInTheDocument());
    expect(reads(calls).at(-1)!.url).toBe("/api/data/sheets?lang=uz");
    expect(dialog().getByRole("heading", { name: "2. Qaysi ustun nima" })).toBeInTheDocument();
    expect(field("Summa").value).toBe("Tushum");
    expect(field("Summa").closest("label")).toHaveTextContent("Summa kerak");
    expect(dialog().getByText("Birinchi qatorlar · 240 qator")).toBeInTheDocument();
    expect(document.querySelector('[data-sample="date"]')).toHaveTextContent("masalan: 2026-03-01, 2026-03-02");
    await userEvent.click(byId("sheet-try"));
    await waitFor(() => expect(sent(calls, "/api/data/sheets/check")).toHaveLength(1));
    expect(sent(calls, "/api/data/sheets/check")[0].url).toBe("/api/data/sheets/check?lang=uz");
    await waitFor(() => expect(byId("sheet-result").querySelector(".sheet-sum")).toHaveTextContent("1 qator o‘qildi · 1 filial"));
    expect(dialog().getByRole("button", { name: "Saqlash va ishlatish" })).toBeEnabled();
  });
});
