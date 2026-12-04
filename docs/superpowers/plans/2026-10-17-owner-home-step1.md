# Owner Home, Step 1 (the business page) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The web pages' home becomes the owner's business page: three big numbers, "needs attention", a second row, detail on tap, hide/add/reorder, live — all from the company's real systems, never from the model.

**Architecture:** Capability contracts gain a `pulse:` section describing their blocks; the runtime's scheduler calls those contract questions directly (no model), keeps every reading in a new `pulse` Django app, and the page (read-only store) assembles blocks, comparisons from the kept history, and streams changes. The conversation monitor stays at `#live`, one level down.

**Tech Stack:** Python 3.10+, pydantic 2, Django 5.2, PostgreSQL, React 19 + TypeScript + Vite, Vitest; own SVG charts (no chart library).

**Spec:** `docs/superpowers/specs/2026-10-17-owner-home-design.md` (read it first; this plan implements its Phase 1).

## Global Constraints

- Follow CLAUDE.md. **Never commit or push** (the owner commits on request): where a task ends, leave the work uncommitted.
- Only real data: blocks come only from connectors whose `mode == "real"`; an answer with `"demo": true` or `"error"` is never shown as a value.
- Every number is the source's; the platform only sums a list the source returned and computes differences/percentages between two source numbers. Never the model.
- Amounts are never converted between currencies. Big number = `org["company"]["currency"]` (default `UZS`); others listed small under it.
- Opening the page never calls an outside system and never costs AI money.
- No personal data in blocks or breakdowns: no salary per person, phone, address, coordinates; names of staff are allowed.
- The company's clock (`runtime/clock.py`) for "today", "yesterday", "a week ago"; `timestamptz` in the database.
- Permission key `business.view` (EN: "See the business page: sales, money, people and what needs attention"; UZ: "Biznes sahifasini ko'rish: savdo, pul, odamlar va e'tibor talab qiladiganlar").
- Every user-facing text EN + UZ. CSP `'self'`: no inline script/style, no CDN.
- Grey arrow text when there is no history to compare with: EN "not enough history yet", UZ "taqqoslash uchun ma'lumot hali yetarli emas".
- A block whose last collection failed shows its last value and "not updated since HH:MM" (UZ "HH:MM dan beri yangilanmagan"), never zero.

## Review Focus

1. **A connector that answers an error or times out at every collection** → last good value kept, marked stale; the page never shows 0 or crashes. Test in Task 3 and Task 4.
2. **Revenue in two currencies (UZS + USD)** → big number is UZS only, "+ $…" line under it, arrow on UZS. Test in Task 4.
3. **The runtime was down a week ago (no reading near now−7d)** → grey arrow with the "not enough history" text, not a comparison with some other moment. Test in Task 4.
4. **A company with nothing connected for real (fresh install, all demo)** → empty state pointing to Connections; no demo numbers. Test in Task 4 and Task 6.
5. **A web account without `business.view` but with `monitor.view`** → `/` still opens, on the conversations view; the business API answers 403. Test in Task 5.

---

### Task 1: `pulse:` blocks in the capability contracts, and reading a value from an answer

**Files:**
- Modify: `agentco/schema.py` (add `PulseBlock`; add `pulse: List[PulseBlock] = Field(default_factory=list)` to `CapabilityDef` at :152)
- Create: `agentco/pulse/__init__.py`, `agentco/pulse/blocks.py`
- Modify: `marketplace/capabilities/pos.yaml`, `bank.yaml`, `accounting.yaml`, `attendance.yaml`, `ads.yaml`, `crm.yaml`, `stock.yaml`
- Test: `tests/test_pulse_blocks.py`; Modify: `tests/test_contracts.py`

**Interfaces:**
- Produces: `class PulseBlock(Strict)`: `id: str` (unique across the marketplace, e.g. `pos.sales_today`), `name: Text`, `tool: str`, `args: Dict[str, Any] = {}`, `value: str` (a path, see below), `unit: Literal["money","count","text"]`, `good: Literal["up","down","none"] = "up"`, `compare: Literal["same_time_last_week","yesterday_close","none"] = "none"`, `slot: Literal["sales","money","people","attention","second"]`, `rank: int = 0` (lower = preferred within its slot), `every: int = 15` (minutes, 1–1440), `breakdown: Optional[PulseBreakdown] = None`, `attention_when: Optional[str] = None` (`"> 0"`, `"< 0"` …), `kind: Literal["read","stock_cover"] = "read"`.
- `class PulseBreakdown(Strict)`: `rows: str` (path to a list), `label: str` (field in each row), `value: str` (path inside each row).
- Paths: dotted fields, `[]` maps over a list, a trailing aggregate: `branches[].revenue` (sum; a `{currency: amount}` map is summed per currency), `summary.present`, `count(people[status=late])`. Args placeholders resolved on the company's clock: `{today}`, `{yesterday}`, `{days_ago:N}` (all `YYYY-MM-DD`).
- `agentco/pulse/blocks.py`: `resolve_args(args: dict, today: date) -> dict`; `read_value(answer: dict, path: str) -> Union[float, Dict[str, float], None]`; `read_breakdown(answer: dict, spec: PulseBreakdown) -> List[Dict[str, Any]]` (each row `{label, value}`, at most 50, largest first); `catalog_blocks(catalog) -> List[Tuple[str, PulseBlock]]` (capability id, block).

- [ ] **Step 1: Write the failing tests** in `tests/test_pulse_blocks.py`:
  - `test_a_path_sums_a_list_and_each_currency_apart`: `read_value({"branches":[{"revenue":{"UZS":100,"USD":2}},{"revenue":{"UZS":50}}]}, "branches[].revenue") == {"UZS":150.0,"USD":2.0}`.
  - `test_a_path_reads_a_field_and_counts_a_filter`: `read_value({"summary":{"present":7}}, "summary.present") == 7.0`; `read_value({"people":[{"status":"late"},{"status":"present"},{"status":"late"}]}, "count(people[status=late])") == 2.0`.
  - `test_a_null_or_missing_number_is_none_not_zero`: `read_value({"rows":[{"sellable":None}]}, "rows[].sellable") is None`; `read_value({}, "summary.present") is None`.
  - `test_args_are_dates_on_the_companys_clock`: `resolve_args({"date_from":"{today}","date_to":"{days_ago:7}"}, date(2026,10,17)) == {"date_from":"2026-10-17","date_to":"2026-10-10"}`.
  - `test_a_breakdown_is_labelled_rows_largest_first_at_most_50`.
- [ ] **Step 2: In `tests/test_contracts.py` add** `test_every_pulse_block_reads_its_own_tools_demo`: for each capability's `pulse` block, the tool exists in that capability, `read_value(demo, block.value)` is not None, its breakdown (if any) gives ≥ 1 row, block ids are unique across capabilities.
- [ ] **Step 3: Run** `.venv/bin/python -m pytest -q tests/test_pulse_blocks.py tests/test_contracts.py` → FAIL (no module / no field).
- [ ] **Step 4: Implement** `PulseBlock`, `PulseBreakdown`, the `CapabilityDef.pulse` field and `agentco/pulse/blocks.py`.
- [ ] **Step 5: Add `pulse:` sections** (values from the spec's Defaults; paths chosen from each tool's `returns`):
  - pos: `pos.sales_today` (tool `sales_summary`, args `{date_from: "{today}", date_to: "{today}"}`, value `branches[].revenue`, money, slot `sales`, rank 0, compare `same_time_last_week`, every 5, breakdown by branch).
  - crm: `crm.deals_won_today` (slot `sales`, rank 1) and `crm.deals_open` (slot `second`).
  - accounting: `accounting.income_month` (slot `sales`, rank 2) and `accounting.profit_month` (slot `money`, rank 1).
  - bank: `bank.cash` (tool `balances`, value `accounts[].balance` summed per `currency` — use path `accounts[].balance@currency`, i.e. `@field` groups by that field; add this to `read_value` and its test), slot `money`, rank 0, compare `yesterday_close`, every 60, breakdown by account (masked as returned).
  - attendance: `attendance.at_work` (tool `attendance_day`, args `{date: "{today}"}`, value `summary.present`, count, slot `people`, every 5, breakdown people → label `employee`, value `status`), `attendance.late` (`summary.late`, slot `attention`, `attention_when: "> 0"`, good `down`).
  - ads: `ads.spend_today` (slot `second`, good `none`).
  - stock: `stock.running_out` (kind `stock_cover`, slot `attention`, `attention_when: "> 0"`, every 60) — its value is computed in Task 3.
  - cctv: `cctv.cameras_offline` (tool `camera_status`, count of cameras not online, slot `attention`, `attention_when: "> 0"`, every 10, breakdown by camera).
  - inspection: `inspection.open_defects` (tool `open_defects`, count, slot `attention`, `attention_when: "> 0"`, every 60).
  - Modify also: `marketplace/capabilities/cctv.yaml`, `inspection.yaml`.
- [ ] **Step 6: Run** the two test files → PASS; `make web-catalog docs`.

### Task 2: The `pulse` app: readings and each account's layout

**Files:**
- Create: `agentco/apps/pulse/{__init__.py,apps.py,models.py,managers.py,admin.py,migrations/0001_initial.py}`
- Modify: `agentco/config/settings.py:72-88` (add `"agentco.apps.pulse"`), `tests/test_django_schema.py:21` (add `"pulse"` to `OURS`)
- Test: `tests/test_pulse_store.py`

**Interfaces:**
- Produces models: `PulseReading` (`db_table="pulse_readings"`): `id BigAutoField`, `block text` (1–80), `at timestamptz`, `value jsonb NULL` (number or `{currency: amount}`), `breakdown jsonb NULL`, `error text NULL` (≤ 300), `close_of date NULL` (set for a whole-day closing reading). CHECK: `value IS NOT NULL OR error IS NOT NULL`. Index `pulse_readings_block_at` on `(block, at)`. `PulseLayout` (`db_table="pulse_layouts"`): `id BigAutoField`, `user` FK → `accounts.WebUser` (`on_delete=CASCADE`, unique), `blocks jsonb` (ordered list of `{"id": str, "hidden": bool}`), `changed_at timestamptz`.
- `PulseReadingManager`: `record(block: str, at: datetime, value=None, breakdown=None, error=None, close_of: Optional[date]=None) -> int`; `latest(blocks: Iterable[str]) -> Dict[str, dict]` (last reading per block, plus `last_good` value/at when the last one is an error); `nearest(block: str, at: datetime, within: timedelta) -> Optional[dict]`; `day(block: str, start: datetime, end: datetime) -> List[dict]`; `closes(block: str, since: date) -> List[dict]`; `purge(before: datetime) -> int`.
- `PulseLayoutManager`: `of(user_id: int) -> Optional[List[dict]]`; `save(user_id: int, blocks: List[dict]) -> None`.
- Migration ends with a `RunSQL` granting `business.view` to the `admin` and `viewer` roles (pattern: `staff/migrations/0001_initial.py`), with its reverse.

- [ ] **Step 1: Write the failing tests**: `test_readings_are_kept_and_the_latest_good_value_survives_an_error`, `test_the_nearest_reading_is_found_only_within_its_window` (a reading 30 min off with `within=10 min` → None), `test_a_layout_is_one_per_account`, `test_admin_and_viewer_roles_get_business_view`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_pulse_store.py tests/test_django_schema.py` → FAIL.
- [ ] **Step 3: Implement** the app (models, managers returning dicts, migration via `DATABASE_URL=… ./manage.py makemigrations pulse`, then append the grant `RunSQL`); add `business.view` to `agentco/apps/accounts/permissions.py` `PERMISSIONS` (texts from Global Constraints).
- [ ] **Step 4: Run** → PASS.

### Task 3: The runtime collects

**Files:**
- Create: `agentco/pulse/collect.py`, `agentco/pulse/platform.py`
- Modify: `agentco/runtime/scheduler.py` (call `collect_pulse` after the license gate in `run_due`; `purge` readings older than 400 days in `daily_maintenance`)
- Test: `tests/test_pulse_collect.py`

**Interfaces:**
- Consumes: Task 1 `catalog_blocks`, `resolve_args`, `read_value`, `read_breakdown`; Task 2 `PulseReadingManager`.
- Produces: `collect_pulse(engine, now: datetime) -> Optional[str]` (returns `"pulse: N block(s) collected"` when any ran, else None); `active_blocks(engine) -> List[Tuple[str, PulseBlock]]` (capability blocks whose connector `mode == "real"` plus platform blocks); `PLATFORM_BLOCKS: List[PulseBlock]` in `platform.py` with ids `platform.ai_cost_today` (slot `second`, value = `store.spent_today()`, unit money in `USD`, shown against `engine.budget`), `platform.approvals_waiting` (slot `attention`, count of pending approvals older than 24 h, `attention_when "> 0"`, breakdown by department via `engine.approval_department`), `platform.unverified_answers` (slot `attention`, flagged answers today, `attention_when "> 0"`); `platform_value(engine, block_id, now) -> Tuple[value, breakdown]`.
- `stock_cover(engine, now) -> Tuple[int, List[dict]]`: products whose `sellable` ÷ (units sold in the last 30 days ÷ 30) < `days` (default 7, company.yaml `pulse: {stock_days: N}` if present; add that optional key to the company schema), from `stock:stock_levels` and `pos:product_sales` (`group_by: product`, last 30 days); a product with no sales is not "running out"; a null `sellable` is skipped.

- [ ] **Step 1: Write the failing tests** (a fake connector impl in `engine.connector_tools`):
  - `test_only_real_systems_are_collected_and_demo_answers_never_kept`
  - `test_each_block_runs_at_its_own_interval_once_per_slot` (uses `store.claim_schedule(f"pulse:{block.id}", slot)`)
  - `test_a_failing_system_records_the_error_and_keeps_the_last_good_value`
  - `test_yesterdays_close_is_recorded_once_after_midnight` (for blocks with `compare` set: the first collection of a new day also asks the source for yesterday with `{today}`→yesterday's date and records it with `close_of=yesterday`)
  - `test_stock_running_out_uses_seven_days_of_recent_sales`
  - `test_platform_blocks_count_old_approvals_and_unverified_answers`
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_pulse_collect.py` → FAIL.
- [ ] **Step 3: Implement** `collect.py`, `platform.py`, the scheduler wiring; each call wrapped so one failing block never stops the others (audit `pulse_error` with block id and error type only).
- [ ] **Step 4: Run** → PASS; then `.venv/bin/python -m pytest -q tests/test_scheduler*.py tests/test_attendance_checkin.py` → PASS.

### Task 4: Assembling the page: slots, comparisons, currencies

**Files:**
- Create: `agentco/pulse/view.py`
- Test: `tests/test_pulse_view.py`

**Interfaces:**
- Consumes: Task 2 managers (through a `reads` object passed in), Task 3 `active_blocks`.
- Produces: `assemble(blocks: List[Tuple[str, PulseBlock]], latest: Dict[str, dict], history: Callable[[str, datetime], Optional[dict]], closes: Callable[[str], Optional[dict]], layout: Optional[List[dict]], currency: str, now: datetime, lang: str) -> dict` returning `{"empty": bool, "top": [Card], "attention": [Card], "second": [Card], "available": [{"id","name"}], "as_of": iso}`. `Card = {"id","name","unit","main": number|None,"currency": str|None,"others": {cur: amount},"text": str,"compare": {"state": "up"|"down"|"flat"|"none","good": bool|None,"pct": float|None,"against": str},"stale_since": iso|None,"at": iso}`.
- Rules: `top` = for each of `sales`, `money`, `people`, the lowest-`rank` block with a good value; `attention` = blocks in slot `attention` whose value meets `attention_when` (others hidden); `second` = slot `second`; a layout reorders and hides, and may move any available block into `second`; `same_time_last_week` compares with `history(block, now − 7 days)` within 10 minutes, `yesterday_close` with `closes(block)`; no comparison point → `state "none"` and the grey text; `pct` from the main currency only.

- [ ] **Step 1: Write the failing tests**: `test_the_top_row_takes_the_first_available_of_each_slot`, `test_two_currencies_show_the_main_one_big_and_the_others_small`, `test_no_reading_near_a_week_ago_means_no_comparison`, `test_attention_shows_only_what_is_wrong`, `test_a_stale_block_keeps_its_last_value_and_says_since_when`, `test_nothing_real_connected_is_the_empty_state`, `test_a_layout_hides_reorders_and_adds`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** `assemble` (pure; no database). **Step 4: Run** → PASS.

### Task 5: The page's API and the home route

**Files:**
- Create: `agentco/apps/pages/services/business.py`, `agentco/apps/pages/views/business.py`
- Modify: `agentco/apps/pages/urls.py`, `agentco/apps/pages/views/pages.py:24` and `agentco/apps/accounts/permissions.py` `PAGES` (`/` opens with `business.view` OR `monitor.view`), `agentco/apps/core/site.py` (a `business` service and its watcher, like `monitor`)
- Test: `tests/test_business_page.py`

**Interfaces:**
- Consumes: Task 4 `assemble`, Task 2 managers, Task 3 `active_blocks` (on the page side computed from `org.json` + the catalog, not from a live engine).
- Produces routes (each `@methods` + `@requires("business.view")`): `GET /api/business?lang=` → `assemble(...)`; `GET /api/business/block?id=&lang=` → `{"card": Card, "breakdown": [{label, value}], "today": [{at, value}], "days": [{date, value}] (last 30 closes), "source": str, "at": iso}`; `POST /api/business/layout {"blocks": [{"id","hidden"}]}` → the new page (only ids from `available`; ≤ 40); `GET /api/business/stream` → SSE `{"type":"pulse"}` whenever a newer reading exists (poll the latest `at` every 5 s through `event_stream`/`live_stream`).
- `Business(company_dir, store=None)` service on a read-only store (`company_store(..., migrate=False, read_only=True)`), except `save_layout`, which uses a writable store; audited `business.layout` (account id, block ids).

- [ ] **Step 1: Write the failing tests**: `test_the_business_page_needs_business_view` (403 without it), `test_home_opens_for_monitor_only_accounts_on_conversations`, `test_the_overview_and_a_block_come_from_kept_readings`, `test_a_layout_accepts_only_offered_blocks_and_is_audited`, `test_the_stream_says_when_a_new_reading_arrives`, `test_the_page_never_calls_a_connector` (connector tools patched to raise).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS; `.venv/bin/python -m pytest -q tests/test_django_security.py` → PASS.

### Task 6: The home view in the pages

**Files:**
- Create: `frontend/src/pages/monitor/home/{HomeView.tsx,Card.tsx,BlockDetail.tsx,Customize.tsx,logic.ts,types.ts,texts.ts,fixtures.ts,HomeView.test.tsx,logic.test.ts}`, `home.css` rules appended to `monitor.css`
- Modify: `frontend/src/pages/monitor/route.ts` (`"home"` in `VIEWS`, gate `business.view`, default view `home` when allowed else `live`), `MonitorPage.tsx:41` (`VIEW_COMPONENTS`), `Nav.tsx` (Home first; `#live` labelled EN "Conversations" / UZ "Suhbatlar"), `types.ts:4-6` (`Permission` += `"business.view"`), `frontend/src/test/monitor.tsx` (`ALL` += `business.view`)
- Then: `make pages`

**Interfaces:**
- Consumes: Task 5 routes and the `Card` shape.
- Produces: `HomeView(props: ViewProps)`; `formatMoney(n: number, currency: string, lang: Lang): string` ("18 450 000 so'm" / "$1,240"); `arrow(compare): {symbol: "▲"|"▼"|"–", tone: "good"|"bad"|"none"}`.
- Layout: phone first (one column; top row stacked), wide screens three columns; a card shows name, big number, `others` line, arrow + percent or the grey text, "not updated since" when stale. Tapping a card opens `BlockDetail` (breakdown table, today's line and 30-day bars drawn with own SVG — reuse `insights/insights.ts` `layoutChart` where it fits, source and time). `Customize` lists `available` with show/hide and up/down, saves through `POST /api/business/layout`. Live: `EventSource("/api/business/stream")`, refetch on `{"type":"pulse"}`. Empty state: EN "Connect your systems to see your business here." + link `#connections`; UZ "Biznesingizni shu yerda ko'rish uchun tizimlaringizni ulang."

- [ ] **Step 1: Write the failing tests**: cards render main/others/arrow; grey "not enough history yet"; stale text; attention hidden when empty; tapping opens the detail with its table; customize hides a card and posts the layout with the CSRF header; a `pulse` event refetches; empty state links to Connections; `#` with `business.view` lands on Home, without it on Conversations.
- [ ] **Step 2: Run** `cd frontend && npx vitest run src/pages/monitor/home` → FAIL. **Step 3: Implement.** **Step 4: Run** `npx tsc --noEmit -p . && npx vitest run` → PASS; `make pages`; `.venv/bin/python -m pytest -q tests/test_frontend.py` → PASS.

### Task 7: Docs and the whole suite

**Files:**
- Create: `docs/business-home.md` (what the owner sees; where blocks come from; how a connector author adds `pulse:`; what is kept and for how long)
- Modify: `docs/integrations.md` (a "Pulse blocks" section), `docs/web-access.md` (`business.view`), `CLAUDE.md` (one Layout line for `agentco/pulse` + `apps/pulse` + the Home view; one Rules line: blocks are contract questions read without the model, only real data, never converted)

- [ ] **Step 1:** Write the docs.
- [ ] **Step 2: Run** `make test` → all pass (about 640+); `cd frontend && npx tsc --noEmit -p . && npx vitest run` → all pass.
- [ ] **Step 3:** Scan changed files for secrets and client names (no real company names, keys or tokens).
