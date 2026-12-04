/* What the Spreadsheets page's server answers (agentco/apps/pages/services/sheets.py through agentco/apps/pages/views/data.py). Labels,
   hints, capability names and every sentence come in the language asked for (?lang=). */

export interface SheetField {
  id: string;
  label: string;
  type: "date" | "number" | "text";
  required: boolean;
}

/** Where a Google sheet is: its address (or id) as the person pasted it, and the range when one was set. */
export interface GoogleSource {
  google: string;
  range?: string;
}

/** A table as company.yaml keeps it (packages.spreadsheets.config.tables[kind]): a file in sheets/, or a Google sheet
 *  (`source`). It may hold keys the page never writes, columns of unknown fields, or empty columns. */
export interface SheetTable {
  file?: string;
  source?: GoogleSource;
  sheet?: string;
  header_row?: number;
  columns?: Record<string, string>;      // field id → the column's header
}

export interface SheetSummary {
  rows: number;
  skipped: number;
  bad: Record<string, number>;           // field id → values that could not be read
  first_bad: Record<string, number>;     // field id → the first such row (1-based, in the file)
  file: string;                          // the file, or the Google sheet's name
  sheet: string;
  updated: number;                       // the file's time (a Google sheet: when it was read), epoch SECONDS
  source?: { google: string; url: string; sheet: string; range: string };   // only for a Google sheet
  from?: string;                         // "YYYY-MM-DD", only when a date column has values
  until?: string;
  branches?: number;                     // each only when that field is mapped
  products?: number;
  documents?: number;
  suppliers?: number;
}

export interface SheetKind {
  id: string;                            // sales | products | stock | purchases (tables.yaml order)
  label: string;
  hint: string;
  capability: string;
  capability_name: string;
  main: boolean;
  main_kind: string | null;              // an extra table: the main one it adds to
  fields: SheetField[];
  system: { id: string; name: string; mode: string } | null;   // what answers the capability now
  table: SheetTable | null;
  active: boolean;
  summary?: SheetSummary;                // the table is set and readable
  problem?: string;                      // the table is set and cannot be read: why
  code?: string;                         // …and its code (google.no_key, google.not_shared, sheet.no_file …)
}

/** Whether the Google key is saved on the Connections page, and the e-mail Google sheets are shared with. */
export interface GoogleState {
  set: boolean;
  account: string | null;
  problem: string | null;
}

export interface SheetFile {
  name: string;
  size: number;                          // bytes
  modified: number;                      // epoch seconds
  used_by: string[];                     // kind ids
}

/** GET /api/data/sheets */
export interface SheetsOverview {
  kinds: SheetKind[];
  files: SheetFile[];
  max_mb: number;
  google?: GoogleState;
}

/** POST /api/data/sheets/preview (and the upload's answer, with its message). A Google sheet's: `file` is "", `google`
 *  says which sheet was read; its dates come as Google's day numbers, so the columns guessed as dates are shown as
 *  dates, and `dates` has the values of every column that holds only dates, read as dates. */
export interface SheetPreview {
  file: string;
  google?: GoogleSource & { title: string; url: string; range_read: string };
  dates?: Record<string, string[]>;
  sheets: string[];
  sheet: string;
  header_row: number;
  headers: string[];
  rows: (string | number | boolean | null)[][];
  total: number;
  samples: Record<string, (string | number | boolean)[]>;
  guess?: Record<string, string>;        // field id → header, when the kind was sent
}

export interface SheetUploaded extends SheetPreview {
  message: string;
}

/** One question of a check (cli.py check --json): never called (write), not in the spreadsheets (unavailable), or
 *  answered (ok true) or failed (ok false; a connector that did not load has no tool). */
export interface CheckTool {
  capability: string;
  tool: string | null;
  ok: boolean | null;
  write?: boolean;
  unavailable?: boolean;
  error?: string;
  seconds?: number;
  rows?: number | null;
  demo?: boolean;
  sample?: unknown;
  note?: string;
}

export interface CheckReportData {
  connector?: string;
  mode?: string;
  ok: boolean;
  problem?: string;
  missing?: string[];
  name: string;                          // the kind's label (added by the server)
  tools?: CheckTool[];
}

/** POST /api/data/sheets/check */
export interface SheetCheck {
  summary: SheetSummary;
  report: CheckReportData;
}

/** POST save / remove / delete / replace */
export interface SheetDone {
  message: string;
  restarted?: boolean;
}
