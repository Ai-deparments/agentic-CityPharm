/* The Spreadsheets page's server answers in tests: a fictional burger chain with its sales in Excel (tables.yaml's
   four kinds, as agentco/apps/pages/services/sheets.py describes them), in English and Uzbek. */
import { act } from "@testing-library/react";
import { vi } from "vitest";
import { META } from "../../../test/monitor";
import type { SheetCheck, SheetKind, SheetPreview, SheetsOverview } from "./types";

const NOW = Date.parse(META.now) / 1000;
export const UPDATED = NOW - 300;                         // 5 minutes before the server's now
export const MODIFIED = NOW - 3 * 86400;                  // 3 days before

const SALES_FIELDS = (uz: boolean): SheetKind["fields"] => [
  { id: "date", label: uz ? "Sana" : "Date", type: "date", required: true },
  { id: "product", label: uz ? "Mahsulot" : "Product", type: "text", required: true },
  { id: "revenue", label: uz ? "Summa" : "Amount", type: "number", required: true },
  { id: "quantity", label: uz ? "Soni" : "Quantity", type: "number", required: false },
  { id: "branch", label: uz ? "Filial" : "Branch", type: "text", required: false },
];

export const SALES_TABLE = { file: "sales.xlsx", sheet: "Sheet1", header_row: 2,
  columns: { date: "Kun", product: "Taom", revenue: "Tushum", branch: "Filial nomi" } };

export function sales(uz = false, more: Partial<SheetKind> = {}): SheetKind {
  return {
    id: "sales", label: uz ? "Savdo" : "Sales", main: true, main_kind: null, capability: "pos",
    hint: uz ? "Har bir sotuv uchun bitta qator." : "One row per sale: the date, the product and the amount.",
    capability_name: uz ? "savdo tizimi (POS)" : "sales system (POS)", fields: SALES_FIELDS(uz),
    system: { id: "sheets", name: uz ? "Jadvallar" : "Spreadsheets", mode: "real" },
    table: SALES_TABLE, active: true,
    summary: { rows: 120, skipped: 1, bad: { revenue: 2 }, first_bad: { revenue: 14 }, file: "sales.xlsx", sheet: "Sheet1",
      updated: UPDATED, from: "2026-09-01", until: "2026-09-30", branches: 3, products: 1 },
    ...more,
  };
}

export function products(uz = false, more: Partial<SheetKind> = {}): SheetKind {
  return {
    id: "products", label: uz ? "Mahsulotlar va narxlar" : "Products and prices", main: false, main_kind: "sales",
    capability: "pos", hint: uz ? "Narxlar ro‘yxati." : "A price list: the product and its price.",
    capability_name: uz ? "savdo tizimi (POS)" : "sales system (POS)",
    fields: [
      { id: "product", label: uz ? "Mahsulot" : "Product", type: "text", required: true },
      { id: "price", label: uz ? "Narx" : "Price", type: "number", required: false },
    ],
    system: { id: "sheets", name: "Spreadsheets", mode: "real" }, table: null, active: false, ...more,
  };
}

export function stock(uz = false, more: Partial<SheetKind> = {}): SheetKind {
  return {
    id: "stock", label: uz ? "Qoldiq" : "Stock", main: true, main_kind: null, capability: "stock",
    hint: uz ? "Bor qoldiq." : "What is on hand: the product and its quantity.",
    capability_name: uz ? "ombor va qoldiq" : "stock and warehouse",
    fields: [
      { id: "product", label: uz ? "Mahsulot" : "Product", type: "text", required: true },
      { id: "quantity", label: uz ? "Qoldiq" : "On hand", type: "number", required: true },
    ],
    system: { id: "iiko", name: "Iiko (restaurant POS)", mode: "mock" }, table: null, active: false, ...more,
  };
}

export function purchases(uz = false, more: Partial<SheetKind> = {}): SheetKind {
  return {
    id: "purchases", label: uz ? "Xarid buyurtmalari" : "Purchase orders", main: false, main_kind: "stock",
    capability: "stock", hint: uz ? "Ta’minotchilarga buyurtmalar." : "Orders to suppliers, one row per product line.",
    capability_name: uz ? "ombor va qoldiq" : "stock and warehouse",
    fields: [{ id: "document", label: uz ? "Buyurtma" : "Order", type: "text", required: true }],
    system: { id: "iiko", name: "Iiko (restaurant POS)", mode: "mock" }, table: null, active: false, ...more,
  };
}

export function overview(uz = false, more: Partial<SheetsOverview> = {}): SheetsOverview {
  return {
    kinds: [sales(uz), products(uz), stock(uz), purchases(uz)],
    files: [
      { name: "old.csv", size: 900, modified: MODIFIED, used_by: [] },
      { name: "sales.xlsx", size: 52300, modified: MODIFIED, used_by: ["sales"] },
    ],
    max_mb: 20,
    ...more,
  };
}

/** A company that has not used a spreadsheet yet: nothing set, no files. */
export function fresh(more: Partial<SheetsOverview> = {}): SheetsOverview {
  return {
    kinds: [sales(false, { table: null, active: false, summary: undefined }), products(), stock(), purchases()],
    files: [], max_mb: 20, ...more,
  };
}

export function preview(more: Partial<SheetPreview> = {}): SheetPreview {
  return {
    file: "march.xlsx", sheets: ["Sheet1", "Totals"], sheet: "Sheet1", header_row: 2,
    headers: ["Kun", "Taom", "Tushum", "Filial nomi", "(5)"],
    rows: [
      ["2026-03-01", "Burger", 12500.5, "Chilonzor", null],
      ["2026-03-02", "Cola", 8000, "Yunusobod", true],
      ["2026-03-02", "Fries", 9000, "Chilonzor", null],
      ["2026-03-03", "Burger", 12500.5, "Chilonzor", null],
      ["2026-03-03", "Cola", 8000, "Yunusobod", null],
      ["2026-03-04", "Sixth row", 1, "Chilonzor", null],
    ],
    total: 240,
    samples: { Kun: ["2026-03-01", "2026-03-02"], Taom: ["Burger", "Cola", "Fries"], Tushum: [12500.5, 8000], "Filial nomi": ["Chilonzor"],
      "(5)": [true] },
    guess: { date: "Kun", product: "Taom", revenue: "Tushum", branch: "Filial nomi" },
    ...more,
  };
}

export const CHECK: SheetCheck = {
  summary: { rows: 1, skipped: 2, bad: { date: 1 }, first_bad: { date: 7 }, file: "march.xlsx", sheet: "Sheet1", updated: UPDATED,
    branches: 1 },
  report: {
    connector: "sheets", mode: "real", ok: true, problem: "", name: "Sales",
    tools: [
      { capability: "pos", tool: "sales_summary", seconds: 0.42, ok: true, rows: 12, demo: false, note: "From march.xlsx",
        sample: { period: "2026-03", rows: [
          { date: "2026-03-01", product: "Burger", revenue: 12500.5, more: { a: 1 }, paid: true },
          { date: "2026-03-02", product: "Cola", revenue: 8000, more: null, paid: false },
          { date: "2026-03-03", product: "Fries", revenue: null, more: null, paid: true },
          { date: "2026-03-04", product: "Fourth", revenue: 1, more: null, paid: true },
        ] } },
      { capability: "pos", tool: "refund", ok: null, write: true },
      { capability: "stock", tool: "inventory", seconds: 0.1, ok: null, unavailable: true, error: "No stock table." },
    ],
  },
};

/** The network fails for every request whose address has `part` (the fake server still records it), as the browser's
 *  fetch fails when the server cannot be reached. */
export function cut(part: string): void {
  const answer = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const res = await answer(input, init);
    if (String(input).includes(part)) throw new TypeError("Failed to fetch");
    return res;
  }));
}

/** Holds the answer to the `nth` request whose address has `part` until the test lets it go (the request itself is
 *  made, and recorded by the fake server, at once). */
export function hold(part: string, nth = 0): () => Promise<void> {
  const answer = globalThis.fetch;
  let open!: () => void;
  const gate = new Promise<void>((resolve) => { open = resolve; });
  let seen = 0;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const res = answer(input, init);
    if (String(input).includes(part) && seen++ === nth) await gate;
    return res;
  }));
  return async () => {
    await act(async () => {
      open();
      await gate;
    });
  };
}
