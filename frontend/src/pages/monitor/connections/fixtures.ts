/* What the tests' pretend server answers for Connections: a fictional burger chain's five systems, one in each
   state, in the server's order (needs attention first, real last). */
import type { CheckReportData, ConnectionsPage, System } from "./types";

const base: Omit<System, "id" | "name" | "state" | "capabilities"> = {
  status: "ready", can_real: true, mode: "mock", keys: [], missing: [], docs: "", notes: "", sheets: false,
  unmapped: [], copies: "nothing", personal_data: false, agents: 0, departments: [], last_check: null,
};

export const IIKO: System = {
  ...base, id: "iiko", name: "Iiko", state: "keys", mode: "real",
  keys: [
    { var: "IIKO_LOGIN", set: true, label: "API login", where: "iikoOffice → Settings → API", secret: false, example: "api-login" },
    { var: "IIKO_PASSWORD", set: false, label: "", where: "", secret: true, example: "" },
  ],
  missing: ["IIKO_PASSWORD"],
  docs: "https://api-ru.iiko.services/docs",
  capabilities: [
    { id: "pos", name: "sales", others: [
      { id: "billz", name: "Billz", status: "ready", can_real: true },
      { id: "poster", name: "Poster", status: "planned", can_real: false },
    ] },
    { id: "stock", name: "stock", others: [
      { id: "moysklad", name: "MoySklad", status: "mock-only", can_real: false },
    ] },
  ],
  agents: 4, departments: ["Analytics", "Finance", "HR", "Leadership"],
};

export const SHEETS: System = {
  ...base, id: "sheets", name: "Spreadsheets", state: "sheet", mode: "real", sheets: true, unmapped: ["stock", "sales"],
  capabilities: [{ id: "stock", name: "stock", others: [] }],
  agents: 1, departments: ["Analytics"],
  last_check: { at: "2026-10-08T12:00:00+0500", mode: "real", ok: false, passed: 1, total: 2 },
};

export const AMO: System = {
  ...base, id: "amocrm", name: "amoCRM", state: "demo", status: "mock-only", can_real: false,
  capabilities: [{ id: "crm", name: "customers", others: [] }],
};

export const METRICOOL: System = {
  ...base, id: "metricool", name: "Metricool", state: "off", mode: "off",
  keys: [{ var: "METRICOOL_TOKEN", set: true, label: "Token", where: "", secret: true, example: "" }],
  capabilities: [{ id: "social", name: "social media", others: [] }],
};

export const DIDOX: System = {
  ...base, id: "didox", name: "Didox", state: "real", mode: "real",
  keys: [{ var: "DIDOX_TOKEN", set: true, label: "Token", where: "", secret: true, example: "" }],
  copies: "invoices", personal_data: true,
  capabilities: [{ id: "edo", name: "documents", others: [] }],
  agents: 2, departments: ["Finance"],
  last_check: { at: "2026-10-08T13:55:00+0500", mode: "real", ok: true, passed: 3, total: 3 },
};

export const PAGE: ConnectionsPage = {
  systems: [IIKO, SHEETS, AMO, METRICOOL, DIDOX],
  summary: { real: 1, demo: 1, off: 1, keys: 1, sheet: 1 },
};

/** A check that asked five questions: answered with rows, answered with demo data, skipped (changes data), no data,
 *  failed. */
export const REPORT: CheckReportData = {
  connector: "didox", mode: "real", ok: false, problem: "", tried: false, name: "Didox",
  tools: [
    { capability: "edo", tool: "documents", ok: true, seconds: 1.234, rows: 12, demo: false, note: "only the last 30 days",
      sample: { total: 12, items: [
        { number: "A-1", sum: 1200, buyer: null, lines: [{ x: 1 }] },
        { number: "A-2", sum: 50.5, buyer: "Oqtepa", lines: [] },
        { number: "A-3", sum: 0, buyer: "Evos", lines: [] },
        { number: "A-4", sum: 9, buyer: "x", lines: [] },
      ] } },
    { capability: "edo", tool: "counterparties", ok: true, seconds: 0.5, rows: null, demo: true, sample: [{ a: 1 }] },
    { capability: "edo", tool: "sign_document", ok: null, write: true },
    { capability: "edo", tool: "contracts", ok: null, unavailable: true, seconds: 0.1, error: "no contracts table" },
    { capability: "edo", tool: "acts", ok: false, seconds: 2, error: "HTTP 500 from Didox" },
  ],
};
