/* A Google sheet as a table's source on the Spreadsheets page: chosen instead of a file, its address and range read
   with the Google key saved on the Connections page, its columns mapped as a file's, checked and saved as
   `source: {google, range}`; what Google refuses is said in the page's words, with the way to Connections when the key
   is the problem. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { renderMonitor } from "../../../test/monitor";
import type { Call, Routes } from "../../../test/server";
import { CHECK, fresh, overview, preview, sales, UPDATED } from "./fixtures";
import type { SheetPreview, SheetsOverview } from "./types";

const SHEETS = "GET /api/data/sheets";
const EMAIL = "agentco-reader@demo-project.iam.gserviceaccount.com";
const SHEET_ID = "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms";
const ADDRESS = `https://docs.google.com/spreadsheets/d/${SHEET_ID}/edit#gid=0`;
const KEYED = { google: { set: true, account: EMAIL, problem: null } };

const sent = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.path === path);
const card = (label: string) => screen.getByText(label, { selector: ".sys-name b" }).closest("article")!;
const dialog = () => within(screen.getByRole("dialog"));
const byId = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const field = (label: string) => dialog().getByLabelText(new RegExp(`^${label}`)) as HTMLSelectElement;

/** A Google sheet's preview: its day numbers already dates under the guessed date column, and a column of only dates. */
function googlePreview(more: Partial<SheetPreview> = {}): SheetPreview {
  return preview({
    file: "", sheets: ["Sotuv", "Qoldiq"], sheet: "Sotuv", header_row: 3,
    headers: ["Sana", "Mahsulot", "Summa", "Filial", "Kun"],
    rows: [["2026-10-01", "Lavash", 64000, "Chilonzor", 46300]],
    total: 5,
    samples: { Sana: ["2026-10-01", "2026-10-02"], Mahsulot: ["Lavash"], Summa: [64000], Filial: ["Chilonzor"], Kun: [46300, 46301] },
    dates: { Sana: ["2026-10-01", "2026-10-02"], Kun: ["2026-10-05", "2026-10-06"] },
    guess: { date: "Sana", product: "Mahsulot", revenue: "Summa", branch: "Filial" },
    google: { google: ADDRESS, range: "Sotuv!A1:F", title: "Savdo 2026", url: `https://docs.google.com/spreadsheets/d/${SHEET_ID}/edit#gid=0`,
      range_read: "Sotuv!A1:F1000" },
    ...more,
  });
}

async function openSheets(data: SheetsOverview, routes: Routes = {}) {
  const page = await renderMonitor("#sheets", { [SHEETS]: { body: data }, ...routes });
  await screen.findByText(/Sales, stock or prices kept in Excel/);
  return page;
}

async function chooseGoogle(kind = "Sales", button = "Use a spreadsheet") {
  await userEvent.click(within(card(kind)).getByRole("button", { name: button }));
  await userEvent.click(dialog().getByRole("button", { name: "A Google sheet" }));
}

describe("a Google sheet on the Spreadsheets page", () => {
  it("is read by its address and range, mapped, checked and saved as the table's source", async () => {
    const { calls } = await openSheets(fresh(KEYED), {
      "POST /api/data/sheets/preview": { body: googlePreview() },
      "POST /api/data/sheets/check": { body: CHECK },
      "POST /api/data/sheets/save": { body: { message: "Sales now come from Savdo 2026: the agents use it from their next question.",
        restarted: true, google: SHEET_ID } },
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Use a spreadsheet" }));
    const toFile = dialog().getByRole("button", { name: "A file (.xlsx, .csv)" });
    const toGoogle = dialog().getByRole("button", { name: "A Google sheet" });
    expect(toFile).toHaveAttribute("aria-pressed", "true");
    expect(toFile.closest(".seg")).toHaveAttribute("aria-label", "Where the table is");
    await userEvent.click(toGoogle);
    expect(toGoogle).toHaveAttribute("aria-pressed", "true");
    expect(toGoogle).toHaveClass("on");
    expect(dialog().getByRole("heading", { name: "1. The Google sheet" })).toBeInTheDocument();
    expect(byId("sheet-drop")).toBeNull();
    const share = byId("sheet-share");
    expect(share).toHaveTextContent(`Share the sheet with ${EMAIL} as Viewer (Share → add the e-mail → Viewer), then read it here.`);
    expect(share.querySelector("code")).toHaveTextContent(EMAIL);
    const read = dialog().getByRole("button", { name: "Read the sheet" });
    expect(read).toBeDisabled();                                   // nothing to read yet
    expect(byId("sheet-save")).toBeDisabled();

    await userEvent.type(dialog().getByLabelText(/^The sheet's address/), ADDRESS);
    await userEvent.type(dialog().getByLabelText(/^Range \(optional\)/), "Sotuv!A1:F");
    expect(dialog().getByText("Sheet1!A1:Z — empty: the whole first sheet.")).toHaveClass("hint");
    await userEvent.click(read);
    await waitFor(() => expect(byId("sheet-status").querySelector("p.ok-text")).toHaveTextContent("Read “Savdo 2026”."));
    const [asked] = sent(calls, "/api/data/sheets/preview");
    expect(asked.body).toEqual({ google: ADDRESS, range: "Sotuv!A1:F", sheet: "", header_row: null, kind: "sales" });
    expect(asked.headers["x-csrf-token"]).toBe("csrf-1");
    expect((dialog().getByLabelText("Header row") as HTMLInputElement).value).toBe("3");
    expect([field("Date").value, field("Product").value, field("Amount").value, field("Branch").value])
      .toEqual(["Sana", "Mahsulot", "Summa", "Filial"]);
    const hint = (id: string) => document.querySelector(`[data-sample="${id}"]`);
    expect(hint("date")).toHaveTextContent("e.g. 2026-10-01, 2026-10-02");
    await userEvent.selectOptions(field("Date"), "Kun");           // a column of Google's day numbers, shown as dates
    expect(hint("date")).toHaveTextContent("e.g. 2026-10-05, 2026-10-06");
    await userEvent.selectOptions(field("Quantity"), "Kun");       // the same column under a number: as Google gave it
    expect(hint("quantity")).toHaveTextContent("e.g. 46300, 46301");
    await userEvent.selectOptions(field("Quantity"), "");
    await userEvent.selectOptions(field("Date"), "Sana");

    const table = { source: { google: ADDRESS, range: "Sotuv!A1:F" }, sheet: "Sotuv",
      columns: { date: "Sana", product: "Mahsulot", revenue: "Summa", branch: "Filial" } };
    await userEvent.click(byId("sheet-try"));
    await waitFor(() => expect(sent(calls, "/api/data/sheets/check")).toHaveLength(1));
    expect(sent(calls, "/api/data/sheets/check")[0].body).toEqual({ kind: "sales", table });
    await userEvent.click(byId("sheet-save"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent(calls, "/api/data/sheets/save")[0].body).toEqual({ kind: "sales", table });
    expect(screen.getByRole("status")).toHaveTextContent("Sales now come from Savdo 2026");
  });

  it("reads again with another sheet or header row from the address read, and Enter in a field reads, never saves", async () => {
    const { calls } = await openSheets(fresh(KEYED), {
      "POST /api/data/sheets/preview": (call: Call) => {
        const body = call.body as { sheet: string };
        return { body: googlePreview({ sheet: body.sheet || "Sotuv", google: { ...googlePreview().google!, range: "" } }) };
      },
    });
    await chooseGoogle();
    await userEvent.type(dialog().getByLabelText(/^The sheet's address/), `${SHEET_ID}{Enter}`);
    await waitFor(() => expect(sent(calls, "/api/data/sheets/preview")).toHaveLength(1));
    expect(sent(calls, "/api/data/sheets/preview")[0].body).toEqual({ google: SHEET_ID, range: "", sheet: "", header_row: null, kind: "sales" });
    expect(sent(calls, "/api/data/sheets/save")).toHaveLength(0);
    await waitFor(() => expect(dialog().getByLabelText("Sheet")).toBeInTheDocument());
    await userEvent.selectOptions(dialog().getByLabelText("Sheet"), "Qoldiq");
    await waitFor(() => expect(sent(calls, "/api/data/sheets/preview")).toHaveLength(2));
    expect(sent(calls, "/api/data/sheets/preview")[1].body).toEqual({ google: ADDRESS, range: "", sheet: "Qoldiq", header_row: null,
      kind: "sales" });                                            // the address the preview was read from
  });

  it("sends the person to Connections when the key is missing, and says what Google refused otherwise", async () => {
    let answer: { status: number; body: unknown } = { status: 409, body: {
      error: "Google Sheets is not connected yet: add the Google key on the Connections page (Spreadsheets → Google key).",
      code: "google.no_key" } };
    await openSheets(fresh(), { "POST /api/data/sheets/preview": () => answer });
    await chooseGoogle();
    const share = byId("sheet-share");                             // no key saved: the page says so before anything
    expect(share).toHaveClass("hint-box", "bad");
    expect(share).toHaveTextContent("Google Sheets is not connected yet: add the Google key on the Connections page first.");
    expect(within(share).getByRole("link", { name: "Open Connections" })).toHaveAttribute("href", "#connections");

    await userEvent.type(dialog().getByLabelText(/^The sheet's address/), ADDRESS);
    await userEvent.click(dialog().getByRole("button", { name: "Read the sheet" }));
    const status = byId("sheet-status");
    await waitFor(() => expect(status.querySelector("p.bad-text")).toHaveTextContent("Google Sheets is not connected yet"));
    expect(within(status).getByRole("link", { name: "Open Connections" })).toHaveAttribute("href", "#connections");
    expect(byId("sheet-map")).toBeEmptyDOMElement();

    answer = { status: 400, body: { error: `The Google sheet ${SHEET_ID} is not shared with the service account: open the sheet → Share → add ${EMAIL} as Viewer.`,
      code: "google.not_shared" } };
    await userEvent.click(dialog().getByRole("button", { name: "Read the sheet" }));
    await waitFor(() => expect(status.querySelector("p.bad-text")).toHaveTextContent(`add ${EMAIL} as Viewer`));
    expect(within(status).queryByRole("link")).toBeNull();         // fixed in Google, not on Connections

    await userEvent.click(within(byId("sheet-share")).getByRole("link", { name: "Open Connections" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("opens a saved Google table at its sheet: read again at once, with its saved columns", async () => {
    const saved = { source: { google: ADDRESS, range: "Sotuv!A1:F" }, sheet: "Sotuv", header_row: 3,
      columns: { date: "Sana", product: "Mahsulot", revenue: "Summa" } };
    const googleSummary = { rows: 5, skipped: 1, bad: {}, first_bad: {}, file: "Savdo 2026", sheet: "Sotuv", updated: UPDATED,
      from: "2026-10-01", until: "2026-10-02", branches: 2,
      source: { google: "Savdo 2026", url: `https://docs.google.com/spreadsheets/d/${SHEET_ID}/edit#gid=0`, sheet: "Sotuv", range: "Sotuv!A1:F1000" } };
    const data = overview(false, { ...KEYED, kinds: [sales(false, { table: saved, summary: googleSummary }), ...overview().kinds.slice(1)] });
    const { calls } = await openSheets(data, { "POST /api/data/sheets/preview": { body: googlePreview() } });

    const c = card("Sales");
    expect(c.querySelector(".sheet-facts")).toHaveTextContent("Savdo 2026 · Sotuv · 5 rows · 2026-10-01 — 2026-10-02 · 2 branches · read 5 min ago");
    expect(within(c).queryByRole("button", { name: "Upload a newer file" })).toBeNull();     // it changes in Google
    expect(within(c).getByRole("link", { name: "Open in Google Sheets" }))
      .toHaveAttribute("href", `https://docs.google.com/spreadsheets/d/${SHEET_ID}/edit#gid=0`);
    expect(within(c).getByRole("button", { name: "Columns" })).toHaveClass("primary");

    await userEvent.click(within(c).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(sent(calls, "/api/data/sheets/preview")).toHaveLength(1));
    expect(sent(calls, "/api/data/sheets/preview")[0].body).toEqual({ google: ADDRESS, range: "Sotuv!A1:F", sheet: "Sotuv",
      header_row: 3, kind: "sales" });
    expect(dialog().getByRole("button", { name: "A Google sheet" })).toHaveAttribute("aria-pressed", "true");
    expect((dialog().getByLabelText(/^The sheet's address/) as HTMLInputElement).value).toBe(ADDRESS);
    expect((dialog().getByLabelText(/^Range \(optional\)/) as HTMLInputElement).value).toBe("Sotuv!A1:F");
    await waitFor(() => expect(field("Branch").value).toBe(""));   // the saved columns, not the guess
    expect([field("Date").value, field("Product").value, field("Amount").value]).toEqual(["Sana", "Mahsulot", "Summa"]);
    await waitFor(() => expect(dialog().getByLabelText(/^The sheet's address/)).toHaveFocus());

    await userEvent.click(dialog().getByRole("button", { name: "A file (.xlsx, .csv)" }));    // the other source: start again
    expect(byId("sheet-map")).toBeEmptyDOMElement();
    expect(byId("sheet-drop")).toBeInTheDocument();
    expect(byId("sheet-save")).toBeDisabled();
  });

  it("switching a file's table to a Google sheet and back reads the chosen file again", async () => {
    const { calls } = await openSheets(overview(false, KEYED), {
      "POST /api/data/sheets/preview": (call: Call) => ({ body: preview({ file: (call.body as { file: string }).file }) }),
    });
    await userEvent.click(within(card("Sales")).getByRole("button", { name: "Columns" }));
    await waitFor(() => expect(document.getElementById("sheet-table")).not.toBeNull());
    await userEvent.click(dialog().getByRole("button", { name: "A Google sheet" }));
    expect(byId("sheet-map")).toBeEmptyDOMElement();
    expect((dialog().getByLabelText(/^The sheet's address/) as HTMLInputElement).value).toBe("");
    await userEvent.click(dialog().getByRole("button", { name: "A file (.xlsx, .csv)" }));
    await waitFor(() => expect(document.getElementById("sheet-table")).not.toBeNull());
    expect(sent(calls, "/api/data/sheets/preview").map((c) => (c.body as { file?: string }).file)).toEqual(["sales.xlsx", "sales.xlsx"]);
  });

  it("shows a card whose Google sheet cannot be read, with the way to Connections when the key is the problem", async () => {
    const saved = { source: { google: SHEET_ID }, columns: { date: "Sana", product: "Mahsulot", revenue: "Summa" } };
    await openSheets(overview(false, { kinds: [sales(false, { table: saved, summary: undefined, active: false,
      problem: "Google Sheets is not connected yet: add the Google key on the Connections page (Spreadsheets → Google key).",
      code: "google.no_key" }), ...overview().kinds.slice(1)] }));
    const c = card("Sales");
    expect(c.querySelector(".hint-box.bad")).toHaveTextContent("Google Sheets is not connected yet");
    expect(within(c).getByRole("link", { name: "Open Connections" })).toHaveAttribute("href", "#connections");
    expect(within(c).getByRole("link", { name: "Open in Google Sheets" }))
      .toHaveAttribute("href", `https://docs.google.com/spreadsheets/d/${SHEET_ID}`);  // from the id saved
  });

  it("speaks Uzbek", async () => {
    window.localStorage.setItem("agentco-lang", "uz");
    try {
      await renderMonitor("#sheets", { [SHEETS]: { body: fresh(KEYED) } });
      await waitFor(() => expect(document.querySelector("#sheets-page .systems")).not.toBeNull());
      await userEvent.click(within(card("Sales")).getByRole("button", { name: "Jadvaldan foydalanish" }));     // the fixture's labels are English
      await userEvent.click(dialog().getByRole("button", { name: "Google jadvali" }));
      expect(dialog().getByRole("heading", { name: "1. Google jadvali" })).toBeInTheDocument();
      expect(byId("sheet-share")).toHaveTextContent(`Jadvalni ${EMAIL} ga Viewer (ko‘ruvchi) qilib ulashing`);
      expect(dialog().getByRole("button", { name: "Jadvalni o‘qish" })).toBeDisabled();
    } finally {
      window.localStorage.removeItem("agentco-lang");
    }
  });
});
