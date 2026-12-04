# Instagram Planner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ready videos sent to a content bot are published on the chosen brand's Instagram account at the scheduled time, without any kernel change and without a public link.

**Architecture:** One package, `marketplace/packages/instagram-planner/`: a media inbox (files under a code), a queue table, the `planner` contract for Instagram in its connector `ig-planner` (with a resumable uploader to Meta), a minute job feeding a worker thread, and a content bot polling Telegram in its own thread. The kernel (`agentco/`) is not touched; the package uses only `app.*` and the hub's `api` the way `app.tell` does.

**Tech Stack:** Python 3.11 (image), httpx, PostgreSQL 17, pytest + pytest-django, Docker (tests run in the company image).

**Spec:** `docs/superpowers/specs/2026-11-06-instagram-planner-design.md`

## Global Constraints

- No file under `agentco/`, `frontend/`, `.github/`, `.claude/`, `scripts/`, `bin/`, `install.sh`, `Makefile`, `pyproject.toml`, `manage.py`, `CLAUDE.md` changes (guard.py refuses them).
- Videos only: `video/mp4`, `video/quicktime`; ≤ 20 MB (`max_mb: 20`), checked from Telegram's `file_size` before downloading.
- Inbox: `companydata.home(company_dir) / "media" / "inbox"`, dir 0o700, files 0o600; codes `V-0001`, `V-0002`… per company.
- `late_minutes: 15`, `keep_days: 14`, kept 1 day after publishing; quota cap 100/day read from `content_publishing_limit`.
- Reels ≤ 900 s and ≤ 300 MB; stories ≤ 60 s and ≤ 100 MB.
- Company clock only (`agentco.runtime.clock`: `company_now`, `company_today`), `timestamptz` in the database; never `datetime.now()` for the company's day.
- Never `str(exc)` of a Telegram download (its URL holds the bot token); never a token in a log, audit row or answer.
- User-facing text in uz/ru/en; commits are conventional (`feat:`, `test:`, `docs:`) and end with the Co-Authored-By line.
- Tests never call Meta or Telegram: connectors in mock mode, or httpx/`call` replaced in the test.

## Review Focus

1. Two runtimes (or a restart mid-publish) claim the same due row → published once (`UPDATE … RETURNING` claim; a row left `publishing` > 30 min becomes `failed`, never re-published). Test in Task 4.
2. "Tomorrow 19:00" near midnight / the company's time zone → the stored `publish_at` is 19:00 Asia/Tashkent of the company's next day. Test in Task 2.
3. A file scheduled 13 days ahead is not purged by the 14-day rule (purge skips codes referenced by `scheduled` rows). Test in Task 4.
4. Telegram sends no `file_size` → checked again after download, the file is not kept when over the limit. Test in Task 5.
5. A brand given by @username, name or key, and an unknown brand → resolved or refused listing the brands; never the first brand by default when several exist. Test in Task 2.

---

### Task 0: Test harness in Docker (no commit)

**Files:** Create (scratchpad, not the repo): `<scratchpad>/agentco-test/Dockerfile`

- [ ] **Step 1:** Dockerfile: `FROM agentco-company:local` + `USER root` + `RUN /opt/venv/bin/pip install pytest pytest-django` + `USER agentco`; build as `agentco-test:local`.
- [ ] **Step 2:** Run one existing test file:
  `MSYS_NO_PATHCONV=1 docker run --rm --network agentco_default -v "C:/path/to/agentic:/repo" -w /repo -e AGENTCO_TEST_DATABASE_URL="postgresql://postgres:$PW@db:5432/postgres" agentco-test:local python -m pytest tests/test_attendance_checkin.py -q`
  (`$PW` = POSTGRES_PASSWORD from `services/company/.env`). Expected: all pass.

### Task 1: Media inbox

**Files:**
- Create: `marketplace/packages/instagram-planner/inbox.py`
- Test: `tests/test_instagram_planner.py`

**Interfaces:**
- Produces: `class Inbox(home: Path)`; `Inbox.keep(data: bytes, suffix: str, seconds: float | None) -> dict` (`{"code", "path", "bytes", "seconds"}`); `Inbox.find(code: str) -> Path | None`; `Inbox.remove(code: str) -> None`; `Inbox.purge(now: datetime, keep_days: int, keep: set[str]) -> int`; `CODE = re.compile(r"^V-\d{4,}$")`.

- [ ] **Step 1: Failing tests**
  `test_inbox_keeps_files_under_sequential_codes_only_the_owner_reads` → codes `V-0001`, `V-0002`; dir mode `0o700`, file `0o600`; bytes equal.
  `test_inbox_finds_only_its_own_codes` → `find("V-0001")` is the path; `find("../x")`, `find("V-9999")`, `find("v-0001")` are `None`.
  `test_inbox_purges_old_files_but_keeps_scheduled_ones` → files aged 15 days removed, an aged one in `keep` stays; returns the count.
  `test_media_is_never_company_data` → `"media" not in agentco.companydata.DATA`.
- [ ] **Step 2:** Run (Task 0 command, `tests/test_instagram_planner.py -q`). Expected: FAIL (module missing).
- [ ] **Step 3:** Implement `inbox.py`. Next code = max existing + 1, written with `os.open(..., O_CREAT | O_EXCL, 0o600)` and retried on `FileExistsError` (two workers never share a code); age from the file's mtime.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `feat: instagram-planner media inbox`.

### Task 2: Package, queue and the planner contract for Instagram

**Files:**
- Create: `marketplace/packages/instagram-planner/package.yaml`, `provider.py`, `queue.py`, `connectors/ig-planner/connector.yaml`, `connectors/ig-planner/tools.py`
- Modify: `marketplace/capabilities/planner.yaml` (optional `brand` on all five tools; `media_urls` items: "a public https link, or a media code like V-0412"), `marketplace/connectors/metricool/tools.py` (accept and ignore `brand`)
- Test: `tests/test_instagram_planner.py`

**Interfaces:**
- Consumes: `Inbox` (Task 1).
- Produces: table `planner_posts` (id bigint identity, brand text, kind text CHECK in post/reel/story, media text, caption text, publish_at timestamptz, status text CHECK in scheduled/publishing/published/failed/missed/cancelled, link text, error text, agent text, approval_id bigint, created_at, changed_at; index `planner_posts_due` on `(status, publish_at)`); `queue.Queue(store)` with `add(row) -> int`, `due(now, late_minutes) -> list[dict]` (claims), `mark(id, status, link=None, error=None)`, `upcoming(days, brand=None) -> list[dict]`, `cancel(id) -> bool`, `referenced_codes() -> set[str]`; connector tools `channels(brand="")`, `best_times(network, days=7, brand="")`, `scheduled_posts(days=14, network="", brand="")`, `schedule_post(networks, date, text="", media_urls=None, kind="post", brand="", dry_run=False, …)`, `cancel_post(id, brand="", dry_run=False)`, `bind(store, company_dir)`.

- [ ] **Step 1: Failing tests**
  `test_the_planner_contract_holds_for_ig_planner` → `agentco.contracts` check of `ig-planner` in mock mode passes (as `tests/test_contracts.py` does for every connector).
  `test_schedule_post_previews_then_queues_one_row` → `dry_run=True` returns `preview` naming `@sadaf_uz`, `story`, `2026-11-07 19:00`, `V-0001`, and adds no row; without `dry_run` one `scheduled` row whose `publish_at` is 19:00 Asia/Tashkent.
  `test_a_brand_is_found_by_key_name_or_username_and_never_guessed` → `sadaf`, `Sadaf`, `@sadaf_uz` resolve; `nope` → `{"error": …}` listing the brands.
  `test_schedule_post_refuses_the_past_unknown_codes_and_photos` → past date, `V-0999`, `kind="post"` with a `.jpg` link → errors, no row.
  `test_metricool_still_answers_with_a_brand` → metricool mock `scheduled_posts(brand="x")` answers.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. `package.yaml`: `features: {content: …}`, `config` (`bot_token_env: CONTENT_BOT_TOKEN`, `max_mb: 20`, `late_minutes: 15`, `keep_days: 14`), `data_policy`. `best_times` real: each brand's `online_followers` insight (lifetime, by hour) turned into company-clock hours, top 5. `schedule_post`: `write: true`, `preview: true` (contract).
- [ ] **Step 4:** Run this file and `tests/test_contracts.py tests/test_metricool.py`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: instagram-planner queue and the planner contract for Instagram`.

### Task 3: Resumable upload to Meta

**Files:**
- Modify: `marketplace/packages/instagram-planner/connectors/ig-planner/tools.py`
- Test: `tests/test_instagram_planner.py`

**Interfaces:**
- Produces: `publish_file(brand: str, kind: str, path: Path, caption: str = "") -> dict` (`{"ok": True, "id", "link"}` or `{"error": …, "code": "needs_review" | "too_long" | "too_big" | "meta"}`); mock mode returns a demo link and `"demo": True`.

- [ ] **Step 1: Failing tests** (httpx replaced by a recorder)
  `test_a_story_video_is_uploaded_to_meta_directly` → calls in order: `POST graph.facebook.com/<v>/<ig_user_id>/media` with `media_type=STORIES`, `upload_type=resumable` and no `video_url`; `POST rupload.facebook.com/ig-api-upload/<v>/<container>` with headers `Authorization: OAuth <token>`, `offset: 0`, `file_size: <bytes>` and the file's bytes; `GET <container>?fields=status_code` until `FINISHED`; `POST <ig_user_id>/media_publish`. A reel sends `media_type=REELS`, `share_to_feed=true`, and the caption.
  `test_upload_limits_are_checked_before_meta` → story of 61 s, reel of 301 MB → errors, no HTTP call.
  `test_without_the_publish_permission_it_says_meta_must_approve` → Meta answers `(#10) … instagram_content_publish` → `code == "needs_review"`, message names App Review; the token is in no answer.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement with the Facebook token `META_SYSTEM_USER_TOKEN` and the brand's `ig_user_id` (META_BRANDS); duration from `ffprobe` (present in the image).
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `feat: instagram-planner uploads videos to Meta directly`.

### Task 4: Publishing at the time

**Files:**
- Modify: `marketplace/packages/instagram-planner/provider.py`, `queue.py`
- Test: `tests/test_instagram_planner.py`

**Interfaces:**
- Consumes: `Queue.due/mark/referenced_codes`, `Inbox.find/purge/remove`, `publish_file`.
- Produces: `register(app)` with `@app.schedule("* * * * *")` (claims, hands to a worker), `@app.schedule("daily@04:50")` (purge), chat commands `planner_now <id>` and `planner_move <id>` for the owner's buttons.

- [ ] **Step 1: Failing tests**
  `test_a_due_post_is_published_once` → two claims at the same minute return the row once; after the worker: `published`, link stored, owner told (`app.post("owner", …)` captured), file removed 1 day later by purge.
  `test_a_post_more_than_15_minutes_late_is_missed_and_the_owner_is_told` → 16 min late → `missed`, nothing uploaded, notice has buttons `pkg:instagram-planner:planner_now:<id>` and `…planner_move:<id>`.
  `test_nothing_is_published_while_frozen` → `store.frozen()` true → row stays `scheduled` until 15 min then `missed`; no upload.
  `test_a_stuck_publishing_row_fails_and_is_never_retried` → `publishing` 31 min → `failed`.
  `test_purge_keeps_files_of_scheduled_posts` → see Review Focus 3.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. The worker is one daemon thread with a `queue.Queue`; the minute job only claims and enqueues. Quota: `content_publishing_limit` before each upload; at 100 → `failed` with that reason.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `feat: instagram-planner publishes at the scheduled time`.

### Task 5: The content bot

**Files:**
- Create: `marketplace/packages/instagram-planner/bot.py`
- Modify: `provider.py` (start the bot thread when `CONTENT_BOT_TOKEN` is set)
- Test: `tests/test_instagram_planner.py`

**Interfaces:**
- Consumes: `Inbox.keep`; the hub's `api.person(telegram_id=…)`, `api.may_use("main", person)`, `api.has_feature(person, "content")`.
- Produces: `ContentBot(token, inbox, api, max_mb, call=None, fetch=None)` with `handle(update: dict) -> str | None` (the reply) and `run(stop: threading.Event)`.

- [ ] **Step 1: Failing tests** (Telegram `call`/`fetch` replaced)
  `test_an_allowed_person_gets_a_code_for_a_video` → owner sends `video` (`file_size` 5 MB, `duration` 12) → reply contains `V-0001`, `5.0 MB`, `0:12`; file in the inbox.
  `test_others_are_refused_and_groups_ignored` → stranger → one refusal, nothing downloaded; group chat → `None`.
  `test_size_is_checked_before_and_after_download` → `file_size` 21 MB → refused, no `getFile`; no `file_size` and 21 MB bytes → refused, nothing kept.
  `test_a_failed_download_never_shows_the_token` → `fetch` raises with the token in its text → reply and logs do not contain the token.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement (long polling `getUpdates` with `timeout=25`, offset kept in the package's table so a restart does not re-read).
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `feat: instagram-planner content bot`.

### Task 6: Agents, docs, catalog

**Files:**
- Modify: `marketplace/departments/marketing/agents/ads.yaml` (add `planner:*`, `social:publish_readiness`; instruction lines), `smm.yaml` (instruction lines), `docs/marketing.md` (section "Instagram planner"), `HANDOFF.md`
- Regenerate: `web/js/catalog-data.js`, `docs/provenance.md` (the Makefile's `web-catalog docs` commands, run in the container)

- [ ] **Step 1:** Instructions (uz/en): find the brand; take media as a code; for a reel without a caption watch it (`video:watch_video`) and write one; say the day and hour in words before `schedule_post`; offer `best_times`.
- [ ] **Step 2:** Run `tests/test_catalog*.py tests/test_contracts.py`. Expected: PASS.
- [ ] **Step 3:** Commit `docs: instagram planner for the targetologist and SMM`.

### Task 7: Whole-branch verification

- [ ] **Step 1:** `python scripts/guard.py pr` (in the test container). Expected: no refusal.
- [ ] **Step 2:** The whole suite: `python -m pytest -q` (≈ 8 min). Expected: all pass; report the count.
- [ ] **Step 3:** Local company only (not the repo): `agentco add instagram-planner`, `planner: ig-planner real`, restart; `agentco check ig-planner`. The first real publish only after Meta's App Review and the user's explicit OK.
