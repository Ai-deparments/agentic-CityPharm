# 012 — Spreadsheets as a data source: the company's files answer the contracts, read where they are

Status: accepted (2026-10-06).

## Context

Most small companies the platform is installed for keep their sales, stock or prices in Excel, and many have no system
with an API (the iiko connector, for example, answers demo data so far). The owner asked to make connecting the
company's data "as easy as possible", and said the data "can be anything": an API of some CRM, or an Excel file. With
no system connected, the agents answer from demo data, marked as such.

The agents already ask for capabilities with fixed contracts (`pos:sales_summary`, `stock:stock_levels`), whichever
vendor answers. The question was how a spreadsheet becomes the answer to those questions: what is stored where, and
how a person who does not program sets it up.

## Decision

1. **A spreadsheet is a system like BILLZ.** The `spreadsheets` package brings the connector `sheets`, which
   implements the pos and stock contracts from the company's files. A capability switches to it like to any system
   (`connectors: {pos: {use: sheets, mode: real}}`), so departments, prompts and checks do not change. Demo mode is the
   contracts' demo answers, as for every connector.
2. **Kinds of tables, not one table per question.** `tables.yaml` (in the package) defines four kinds: sales, products
   and prices, stock, purchase orders. Each kind lists its fields (type, needed or not) and the header names that
   usually mean them, in English, Uzbek and Russian. A person maps a file's columns to a kind's fields once. The
   connector computes every answer of a capability from its kinds (slow movers join stock and sales). A main kind
   (sales, stock) switches its capability; the others add to it.
3. **Read where it is, never copied.** The files stay in `<company>/sheets/`. A table is read when an agent asks, and
   kept in memory until the file changes (`agentco/sheets.py`). A newer copy of a file is used from the next question
   on, without a restart or an import. Nothing goes into the database, so there is no second copy to back up, keep in
   step or delete.
4. **The mapping lives in company.yaml, as the package's settings** (`packages: spreadsheets: config: tables:`): the
   file, the sheet, the header row when it is not the one found by itself, and the columns. A connector that comes with
   a package now gets that package's settings (`<ID>_CONFIG`, next to `<ID>_MODE`). This kernel change is generic,
   for any package's connector, and backward compatible: other connectors get `{}`.
5. **A person confirms the guess and sees it work before anything is saved.** The page guesses the header row and the
   columns, shows each column's values, and runs the real connector on the unsaved mapping in a separate process
   (`agentco check sheets --config-stdin`). Saving is refused if the plan would get a new error.
6. **Missing data is said, never made up.** A question whose table is not set answers `{"error", "unavailable": true}`
   (the check shows it as skipped, not failed). A question about dates the file does not cover says which dates it
   covers. Every answer names its source file and when it was saved.

## Considered

- **Import the files into PostgreSQL tables** (typed columns, SQL aggregation). Faster on very large files, and it
  would keep history. But it adds a copy, an import step that can fail half-way, a schema per file, and "upload
  again" becomes "import again". For the sizes these files have (thousands to tens of thousands of rows; at most
  200,000), reading on demand with a cache is fast enough. History belongs to the planned DWH.
- **A generic "tables" tool** (`tables:query` with filters and aggregations over any uploaded sheet). It would serve
  any data, but agents would need new prompts and tools. The contracts' answers would no longer come in one shape
  whichever system answers. Kept as an option for data no contract covers.
- **A Google Sheets "anyone with the link" URL.** It needs no setup, but it makes the company's sales readable by
  anyone who gets the link. Google Sheets will come through the official API with a service account the sheet is
  shared with.

## Costs

- A very large file is read once per runtime process after each change; the first question after an upload waits for
  it (seconds at 200,000 rows).
- Product names are matched across tables by code, or else by name with case, spaces and punctuation ignored. Two
  spellings of one product are two products.
- Excel stores a formula's last value: a file saved by a tool that does not store values reads as empty cells.

## Revisit when

- A company's files grow past what reading on demand serves quickly (an import into the DWH layer then).
- Google Sheets is added (a source next to the uploaded file, same mapping).
- Attendance, bank statements or customers are added as kinds (their contracts are ready).
