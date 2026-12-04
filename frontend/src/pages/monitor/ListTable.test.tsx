import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { filled, folded, found, ListTable, sorted, type Column } from "./ListTable";

vi.mock("./context", () => ({ useMonitor: () => ({ lang: "en" }) }));

interface Row { name: string; branch: string; qty: number | null }
const ROWS: Row[] = [
  { name: "Qoʻqon sovuni", branch: "Andijon", qty: 5 },
  { name: "Gel", branch: "Buxoro", qty: null },
  { name: "Mask", branch: "Andijon", qty: 170 },
];
const COLS: Column<Row>[] = [
  { key: "name", label: "Name", value: (r) => r.name, main: true },
  { key: "branch", label: "Branch", value: (r) => r.branch },
  { key: "qty", label: "Qty", value: (r) => r.qty, right: true },
];
const names = () => within(document.getElementById("t")!).getAllByRole("row").slice(1).map((r) => r.querySelector("b")!.textContent);

describe("a long list", () => {
  beforeEach(() => {
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
  });
  afterEach(() => vi.unstubAllGlobals());

  it("finds by every word asked, whichever apostrophe it was written with", () => {
    expect(folded("Qo‘qon")).toBe(folded("Qoʻqon"));
    expect(found(ROWS, COLS, "qo'qon andijon").map((r) => r.name)).toEqual(["Qoʻqon sovuni"]);
    expect(found(ROWS, COLS, "andijon").length).toBe(2);
    expect(found(ROWS, COLS, "").length).toBe(3);
  });

  it("sorts numbers by size, keeps what is not known last whichever way", () => {
    expect(sorted(ROWS, COLS[2], -1).map((r) => r.qty)).toEqual([170, 5, null]);
    expect(sorted(ROWS, COLS[2], 1).map((r) => r.qty)).toEqual([5, 170, null]);
    expect(sorted(ROWS, undefined, 1)).toEqual(ROWS);
  });

  it("a header press sorts, the most first, then the other way, then the server's order; it says so to a screen reader", async () => {
    render(<ListTable id="t" file="list" rows={ROWS} columns={COLS} rowKey={(r) => r.name} />);
    const qty = screen.getByRole("columnheader", { name: "Qty" });
    await userEvent.click(within(qty).getByRole("button"));
    expect(names()).toEqual(["Mask", "Qoʻqon sovuni", "Gel"]);
    expect(qty.getAttribute("aria-sort")).toBe("descending");
    await userEvent.click(within(qty).getByRole("button"));
    expect(names()).toEqual(["Qoʻqon sovuni", "Mask", "Gel"]);
    await userEvent.click(within(qty).getByRole("button"));
    expect(names()).toEqual(["Qoʻqon sovuni", "Gel", "Mask"]);
    expect(qty.getAttribute("aria-sort")).toBe("none");
  });

  it("leaves out a column no row has a value for, and keeps them all while there are no rows", () => {
    const empty: Column<Row> = { key: "none", label: "Nothing", value: () => null };
    render(<ListTable id="t" file="list" rows={ROWS} columns={[...COLS, empty]} rowKey={(r) => r.name} />);
    expect(screen.queryByRole("columnheader", { name: "Nothing" })).toBeNull();
    expect(screen.getByRole("columnheader", { name: "Qty" })).toBeTruthy();
    expect(filled([], [...COLS, empty])).toHaveLength(4);
  });

  it("shows its main columns, the others on a press; Excel takes every column", async () => {
    const fetcher = vi.fn(async () => new Response(new Blob(["x"]), { status: 200 }));
    vi.stubGlobal("fetch", fetcher);
    const cols: Column<Row>[] = [COLS[0], { ...COLS[1], extra: true }, COLS[2]];
    render(<ListTable id="t" file="list" rows={ROWS} columns={cols} rowKey={(r) => r.name} />);
    expect(screen.queryByRole("columnheader", { name: "Branch" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "All columns" }));
    expect(screen.getByRole("columnheader", { name: "Branch" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Main columns" }));
    expect(screen.queryByRole("columnheader", { name: "Branch" })).toBeNull();
    await userEvent.type(screen.getByRole("searchbox"), "buxoro");                      // found by a hidden column too
    expect(screen.getByText("1 of 3")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Excel" }));
    await waitFor(() => expect(fetcher).toHaveBeenCalled());
    const [, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
    expect(JSON.parse(init.body as string).header).toEqual(["Name", "Branch", "Qty"]);
  });

  it("says how many it found and when nothing was", async () => {
    render(<ListTable id="t" file="list" rows={ROWS} columns={COLS} rowKey={(r) => r.name} />);
    expect(screen.getByText("3 rows")).toBeTruthy();
    await userEvent.type(screen.getByRole("searchbox"), "andijon");
    expect(screen.getByText("2 of 3")).toBeTruthy();
    await userEvent.type(screen.getByRole("searchbox"), " yoq");
    expect(screen.getByText("Nothing found")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Excel" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("Excel takes the list as it stands: found and sorted, numbers as numbers", async () => {
    const fetcher = vi.fn(async () => new Response(new Blob(["x"]), { status: 200 }));
    vi.stubGlobal("fetch", fetcher);
    render(<ListTable id="t" file="list" rows={ROWS} columns={COLS} rowKey={(r) => r.name} />);
    await userEvent.type(screen.getByRole("searchbox"), "andijon");
    await userEvent.click(within(screen.getByRole("columnheader", { name: "Qty" })).getByRole("button"));
    await userEvent.click(screen.getByRole("button", { name: "Excel" }));
    await waitFor(() => expect(fetcher).toHaveBeenCalled());
    const [path, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
    expect(path).toBe("/api/lists/xlsx");
    expect(JSON.parse(init.body as string)).toEqual({ name: "list", header: ["Name", "Branch", "Qty"],
      rows: [["Mask", "Andijon", 170], ["Qoʻqon sovuni", "Andijon", 5]] });
  });

  it("a file that could not be made is said", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    render(<ListTable id="t" file="list" rows={ROWS} columns={COLS} rowKey={(r) => r.name} />);
    await userEvent.click(screen.getByRole("button", { name: "Excel" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("could not be made"));
  });
});
