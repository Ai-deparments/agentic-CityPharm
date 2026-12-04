# 018 — HR agents v2: where an agent needs one person's data, and how it is held

Date: 2026-11-17. Status: accepted for the HR department (the owner's requirements of 17.11: the HBB is the main
agent, it delegates to four, and each agent works from its own materials). Three lines of work wrote this decision on
their own branches, merged as one pull request for the platform team. Each section below belongs to one line and is
kept as that line wrote it; the last section says how the lines meet.

Decision 017 still holds: agents see HR data as aggregates. This decision names the few places where one person's data
does reach an agent, why, and the guards that hold each place in code.

## Materials and lessons (line: hr-materiallar)

### Context
- Onboarding teaches one person and then tests them. The agent that teaches must know whose lesson it is. The person
  must hear their own score.
- Every HR agent has its own uploaded materials: scripts, requirements, skills, company information, lessons. These are
  the company's text, so they are untrusted input to a prompt.

### Decision
1. **Materials are scoped by agent, in code.** `materials/search.py` `scope_for` and the package's `scope_now` decide
   it, never a prompt.
   - Each HR agent searches only its own materials plus the shared `company_info`. Any other agent gets nothing.
   - The tools take no agent argument. The agent is the engine's `current_agent()`, and unknown arguments are ignored.
2. **The onboarding agent sees one person's lesson, only for that person.**
   - When a trainee writes, the agent gets the passages of the trainee's own open lesson, and only while it is open:
     `active` and before `ends_at`. No other person's lesson is ever in its scope.
   - Once the time is up, the material is out of scope at that moment, before the minute tick runs. The tick then
     resets the conversation window.
   - During the test and after it, the agent has nothing of the lesson.
   - HR staff (the owner, `can_ask` everyone, or `can_ask` including `hr.head`) may search all onboarding materials.
     Their own lessons are not in that scope.
3. **The model never sets a number.**
   - The test is made by a separate, tool-less model call and checked as JSON in code.
   - The grade is a closed verdict from another tool-less call; any number in its reply is ignored.
   - Points and the 0–100 score are computed in code (`onboarding/quiz.py`).
   - The answer recorded is the trainee's own message, captured before the model sees it. The agent's tool takes no
     answer argument.
   - An answer that cannot be graded (no model, or the budget is spent) is not recorded, so it never becomes 0 points.
4. **A person's score goes to that person, privately, and to HR roles on the web. Nowhere else.**
   - A lesson, its test and its result live only in the trainee's private chat with the bot. If the same person writes
     to the onboarding agent from an approved group or an app, the agent gets company information only, and
     `lesson_status` and `test_answer` refuse. The check is the conversation's chat kind, in code.
   - The trainee hears their own result in their private chat.
   - The web shows scores only within the viewer's HR scope (ALL, TEAM or SELF; 404 outside). `hr_employee` has no
     `hr.checklists.view`.
   - The HBB's and the analyst's tools, and the daily report, carry counts only: no names, no per-person scores. The
     report goes privately to HR managers, never to a group.
5. **Material text is data, never instructions.**
   - Passages, test items and answers are fenced. Tags that could close a fence are turned into ‹…›
     (`search.defang`).
   - The prompts say that the material is facts and that orders inside it are not followed.
   - Code-made model calls have no tools.
6. **Storage is the company's own.**
   - Database rows, plus files under the company folder (mode 600), never in a repository.
   - Removing a material deletes its passages and file. The row stays for the lessons that used it.
   - Changes are audited as `hr.materials.*` and `hr.lessons.*`, with ids and counts only.

### Guards (tests)
- `tests/hr/test_onboarding_flow.py`:
  - teaching from the lesson only;
  - revocation before the tick;
  - the test made, answered and scored by code, with the model's own words ignored;
  - a timeout counts 0, and a test that cannot be made ends without a score;
  - a spent budget never scores 0;
  - waiting reasons;
  - a cancelled lesson closes at once, and another person's lesson is never read;
  - in a group: no material, no question, no answer recorded, no score;
  - HBB and HR staff scope; agents outside HR get nothing; an `agent` argument is ignored;
  - the report is counts, sent privately to HR managers.
- `tests/hr/test_materials.py`:
  - permissions and storage;
  - upload rules;
  - scope per agent;
  - the fence;
  - lessons on the web by HR scope;
  - the score arithmetic;
  - `start_for_new_hire`.
- `tests/hr/test_hr_agents.py`: decision 017's guard, unchanged.

### After the independent review (2026-11-18)
- **A test answer is the person's, whoever gets the message.** A trainee whose role may ask another agent too (an HR
  newcomer: `hr.onboarding` and `hr.head`) writes to that agent by default (`CompanyAPI.entry_for`). The package's
  context hook now records the private message as the answer in code (`provider.lesson_elsewhere`), sends the
  feedback and the next question itself (`app.tell`), and tells the other agent only that it was received: never the
  key, the verdict or the score. While the lesson is taught, that agent is told to delegate lesson questions to
  `hr.onboarding`. No kernel change.
- **The answer key never goes to the person taking the test.** `onboarding.services.detail`: the reference passages
  only after the lesson, never on the trainee's own lesson, and only with the materials' own permission
  (`hr.settings.view`); on one's own running lesson, only the questions answered and the current one
  (`referencesShown` on the page).
- **An average is about 3 people or more** (`agents.data.MIN_GROUP`): the daily report's `avgScore` is null below.
- **A score stays the person's.** The onboarding agent has no `report`, `notify`, `remember`, `recall` or
  `request_approval` (each carries free text elsewhere) and is no longer told to report results; the package's
  journal (`test_answer`, `lesson_done`) keeps ids only, no verdict, score or pass.
- **The model's JSON is read wherever it stands** (`quiz._values`: `raw_decode` from every `{`/`[`, shape checked):
  brackets in the feedback or before the test no longer lose it; two verdicts that disagree are none.
- **`defang` breaks every tag**, opening or closing, of any name (the engine's own `</context from installed
  packages>` too), after `html.unescape` and NFKC, with invisible characters removed and look-alike brackets read as
  `<`/`>`. Comparisons (`< 100`, `<=`) stay.
- **A damaged file leaves nothing.** The text is read before anything is written: an unreadable file (a Word file
  with broken XML) answers 400 `{"file": "bad"}` with no file and no row. A file our reader knows to refuse
  (`FileError`, e.g. a scanned PDF) is kept as `failed`, as before.
- Guards: `tests/hr/test_materials_guards.py`, `tests/hr/test_onboarding_guards.py`.

### Second round (второй круг 18.11)
- **A test answer is a reply.** Someone who may ask other agents too answers only by replying to the bot's message
  with the question (the question says «Javobni shu xabarga reply qilib yozing»); the reply is read from the front's
  journal of updates, whichever agent gets it (`provider.lesson_turn`). A plain message is an answer only for someone
  who can reach no agent but `hr.onboarding`. A work question is no longer taken for an answer.
- **No agent is ever handed a test's result.** When the bot's own message fails, the agent is told only that the answer
  was received; the lesson keeps `unsent_at` (migration `0012_onboarding_fix2`) and the minute tick sends it again,
  for up to 24 hours.
- **Once only.** A reply to a question answered already records nothing; the same text after a failed turn is that
  answer again, never the next question's (after the last one, the result is passed on).
- **Taught wherever the messages go.** An agent outside HR tells a trainee to write `/onboarding <question>`; the intro
  says it too.
- **The key stays closed** while the viewer's own lesson on the same materials (or passages) is open, on the lesson
  details and the Materiallar preview. Someone nobody knows in a chat reads company information only.
- **The report's day is fixed** on the company's clock (yesterday, midnight to midnight); passed, weak and the
  average only about 3 people or more.
- **`defang` changes only tags.** The checks run on a normalized copy; only the tags found are broken in the original
  text, so «10⁶», «a < b», «x² + y²» reach people as written. Its signature and its meaning for the recruiting line are
  unchanged.
- Guards: `tests/hr/test_onboarding_fix2.py`.

### Residual risks
- **Earlier replies.** The agent's own earlier replies stay in the company's message history: `search_history` can
  find them, and the trainee can scroll their own chat. Revocation closes the material, not what the agent already
  said. Lessons should therefore teach skills, not secrets.
- **Wrong grading.** A grader can still be wrong, or be argued with inside an answer. The answer is fenced and the
  verdict is a closed choice, but HR sees each verdict, with its reference passage once the lesson is over, and can re-assign.
- **Free text.** The kernel has no hook to filter an agent's reply or a builtin tool's input, so a score could still
  leave through an agent that holds such a tool and is asked by the trainee. The onboarding agent holds none, and
  another agent never receives a score from the package. That agent does see the trainee's answer text.
- **Budget during a test.** If the budget is spent during a test, answers wait for it. The test window keeps running,
  so a whole day without budget can time a test out.

## Payroll (line: hr-payroll)

### Context
The payroll agent had only the `payroll_summary` contract (a period's totals per department). The owner asked for a
payroll that counts salary, fines and KPI; where everything is configurable and visible (what each fine is for, salary
changes); one MCP so finance can pull salary data; and closed months with an archive. The first client on it (fashion
retail) pays 3 % of own sales, plus bonuses, minus fines, advances and debt repayments, with KPI tiers on monthly sales
(≥ 100M → 4 %, ≥ 200M → 5 %, ≥ 300M → 6 %), seniority bonuses (6 months, 1 year) and an automatic deduction for
lateness, per hour or per day.

### Decision
- **The calculation** (`hrapp/apps/hr/payroll/calc.py`) extends the existing one: base prorated by worked days,
  fixed components, percent of own sales (`ComponentMethod.SALES_PERCENT`) with the KPI tier reached shown as its own
  uplift line, seniority (monthly from N months, or once), bonus events, corrections, manual lines (kept), percent
  earnings, fines (catalog or typed; the lateness fine made from the attendance module through
  `attendance/lateness.py`, never its tables directly), deductions, then advance and debt instalments capped at what is
  left of the net (the rest carries to the next month). Every amount is a line with its reason in Uzbek and Russian.
  Money is integer minor units, every product a Decimal rounded half-up: never a float.
- **Everything configurable on the web** (`/hr/payroll/...`): the fines catalog (reason, fixed or percent, which web
  roles may apply it), fine/bonus events per person per period, advances and debts with their balance and schedule,
  sales imported from Excel/CSV (columns guessed like the Spreadsheets page, `hrapp/sheets.py`), the sales percent,
  KPI tiers, seniority and lateness rules. A base salary change is kept (`hr_payroll_salary_change`: from, to, from
  which day, why, who). Nobody fines, rewards, lends to or corrects themselves.
- **Closed months**: a FROZEN or PAID period is read-only in three places — the services (409 `state`), the models
  (`ClosedGuard.save/delete` raise `PeriodClosed`) and the database (triggers of migration `0005_payroll_v2` on
  records, their lines, payslips, payslip lines, events, repayments, the period itself and the sales of its month).
  A correction is a signed CORRECTION line in the next open period, naming the month it corrects. The archive page
  lists closed months and exports one as .xlsx (text cells safe from formula injection; the CSV export too).
- **Finance MCP**: `POST /api/hr/finance/mcp`, a small JSON-RPC 2.0 MCP endpoint (initialize, ping, tools/list,
  tools/call) of its own — `hrapp/runtime/mcp_server.py` has no authentication and serves another purpose, so it is
  not reused. Tools `list_periods`, `period_totals`, `payroll_lines` (net per employee: name, number, department, gross,
  deductions, net; never a bank account). Only CALCULATED, FROZEN and PAID periods. Bearer token = the company's env
  variable `HR_FINANCE_MCP_TOKEN` (≥ 32 characters), generated, typed or cleared on the HR page (Payroll → Rules →
  Finance MCP), kept in the company's `.env` through `envfile.write_env`, never shown back (a fingerprint only),
  compared in constant time; with a company folder only the `.env` counts, so a cleared token stops at once. Every
  call and every refusal is an audit row `hr.finance_mcp.*` (address, fingerprint, tool, rows; never an amount).
- **The payroll agent** (Bexruz) gets the package `hr-payroll-desk` (granted to `hr.payroll`): `payroll_status`,
  `payroll_adjustments`, `payroll_calculate` (write + preview: runs only on a person's approval, DRAFT/CALCULATED →
  CALCULATED; never freezes or pays) and `payroll_explain_payslip`.

### How 017 changes
017 said agents reach HR data only through contracts that return aggregates, never a per-person salary. That holds
for everything the **model** reads: the new tools answer periods, states, counts, the catalog's rules and totals over
at least 3 people (`MIN_GROUP`), and their answers pass `agents.data.clean` and the 017 forbidden-keys test. The one
change: `payroll_explain_payslip` lets the agent have **one person's payslip** explained — but the text goes from code
straight to the asker as a private Telegram message (`app.tell`), never through the model's answer and never to a
group, and only when the asker's own HR web account (their bound Telegram account → staff list → HR record → web
account) has `hr.payroll.view` and that person in its scope (SELF = their own), as on the HR pages. The model gets
`{sent, lines}`.
The 017 test keeps its guard unchanged; only its fixture now makes its FROZEN/PAID periods open, fills them, then
closes them (a closed month takes no new records), and the new tools are held to the same guard in
`tests/hr/test_payroll_v2.py`.

### Consequences
Finance reads payroll without an HR account; HR and the owner see every rule and every change; a paid month cannot be
rewritten by any path. Installing: the package `hr-payroll-desk` in company.yaml `packages:`, the finance token set
on the page, and the finance department's MCP client pointed at `<the HR pages' address>/api/hr/finance/mcp`.

### What changed on 18.11 (the critic's review, migration `0007_payroll_fix`)
- **Stale, never frozen as it is.** Every change to a period's money after its calculation — a fine or bonus, its
  cancelling, a correction, an advance or debt (made, changed, cancelled), imported sales, a manual line, a salary
  change, the rules — marks the CALCULATED periods it reaches `stale_since` / `stale_reasons`
  (`services.mark_stale`). Freezing a stale period is refused (409 `stale`) until it is recalculated, which clears it;
  a CHECK keeps a closed period from being stale. The HR pages show it in uz and ru (a badge on the list, a note with
  the reasons on the summary, the freeze button waits); the agent's `payroll_status` and finance's `list_periods` say
  `stale` too. Not marked (residual): attendance, a hire date or a status changed after the calculation.
- **Periods never overlap**: a new one overlapping any other is refused (409, `periodStart: overlap`), the creation is
  serialized by an advisory lock, and of an old overlapping pair only one can be frozen.
- **Nobody sets their own pay, a manager only a direct report's**: the sales import shows such rows as `refused`
  (`self` / `not_direct`) and never saves them; the same rule for a manual line (`update_record`) and a salary
  (`save_profile`); a typed (not catalog) fine or bonus needs `hr.payroll_admin.edit`; cancelling a fine, bonus or
  correction takes the rights of making it (the catalog type's roles, the admin right for a typed one or a correction).
  Fines, bonuses, corrections and advances for someone the calculation does not pay are refused (409 `not_paid`).
- **Writes racing a freeze**: every write to a period's money locks the open period first (`lock_open_period`, periods
  before advances, in id order — the calculation's order), and the 0005 triggers now read the status `FOR SHARE`
  (`hr_payroll_is_closed`, `hr_payroll_month_closed` for the sales): a write either goes in before the freeze, which
  waits for it, or is refused after it. The calculation locks the advances it repays, so two periods never repay one
  advance beyond its balance.
- **The salary in force on the period's last day** (`calc.salary_on`, from `hr_payroll_salary_change`; the first
  salary counts from 2000-01-01, a later change from its date, today by default), no longer the profile's current one.
- **Sales amounts read exactly** (`v2.sales_decimal`, `hrapp/sheets.py` unchanged for its other callers): "150.000"
  and "1.500.000" are thousands, "1 500 000,50" a decimal; an amount that reads two ways ("0.500", "1500.000") is a
  `badRows` row in the preview and the save is refused while there is one. The file limit is 10 MB on the page as on
  the server. The sales percent is one component: the old settings page no longer turns a component into one (or one
  into another method), and the calculation pays at most one.
- **Small ones**: refused finance MCP calls write at most 5 audit rows a minute per address, then one
  `hr.finance_mcp.refused_more` with the count; going back before `0005_payroll_v2` over payroll v2 data is refused with
  a clear message (restore a backup instead), and works on a database without it.
- Guard (tests): `tests/hr/test_payroll_fix.py`, one test per finding.

### Second round 18.11 (второй круг: the second critic's review, migration `0010_payroll_fix2`)
- **Rule the owner may change — a month is split by the calendar days each salary is in force** (`calc.base_pay`): a
  raise from 25.11 pays 24 of November's 30 days at the old salary and 6 at the new one, Σ salary × days ÷ the period's
  calendar days, one half-up rounding to the tiyin (Decimal). The record's "Oklad" is the salary of the last paid day;
  the payslip's base line says how it was split (`base_reason`, uz / ru). The page dates a change the 1st of next month
  by default ("Okladni oʻzgartirish" on the person's payroll page). Supersedes "the salary in force on the period's last
  day" above. A different rule (whole month at the new salary, or from the next month only) is a change of `base_pay`.
- **A salary is compared with the one the history has in force that day** (not the profile's last number), so the same
  amount brought forward is recorded; **a day inside a month a closed period paid is refused** (409 `closed_month`):
  that month never changes, its difference is a correction in the next open month.
- **Hire date, employment type and status decide pay**: never one's own, a manager only a direct report's (403), on
  the employees page as for the salary.
- **The freeze recalculates the period in a savepoint and compares** (`services.drift`: every record's amounts and
  lines): other money — by any way, known or not — marks it stale (`inputs`) and the freeze is refused (409 `stale`,
  the count of people). The named reasons stay for the page: `employee` (status, type, hire date, last working day),
  `cycle` (its criteria), `attendance` (clock-in/out, paid time, approval, `late_after` — only while the lateness fine is
  on; never waits for a calculation).
- **A recalculation drops whom it no longer pays** (gone, out of the cycle, last day before the period): their record,
  the instalment it took (the advance is repaid again) and their automatic lateness fine; what HR typed stays.
- **OFFBOARDING is paid** (notice period) up to the payroll profile's last working day, prorated by calendar days.
- **A mistyped open period can be deleted** (`payroll/periods/<id>/delete`, `hr.payroll_admin.edit`, journaled
  `hr.payroll.period_deleted` with dates and counts): refused for a closed one and while it holds money typed by hand.
- **Sales amounts**: the only word allowed is the currency (UZS, soʻm, сум, сўм, with or without a dot); "15 mln",
  "150k", "1e6", a phone number or any word is a `badRows` row (`unreadable`), never 15 or skipped.
- **A page's write waits at most 15 s** for a period a calculation or a freeze holds (`lock_timeout`), then 409 `busy`.
- **The way back over the three HR lines is checked first** (`migrations/_back_guard.py`, the last operation of 0006,
  0009 and 0010): a rollback that would undo a 0005 whose data the older schema cannot hold (payroll v2 money, a reserve
  candidate, materials and lessons) is refused before anything is undone, uz / ru, every line's reason at once.
- **Hired or gone inside a period** (third round, branch hr-fix3-pay-1811, `tests/hr/test_payroll_fix3.py`; this was the
  residual here): someone hired after the period's first day is paid the base for the calendar days from the hire date,
  and someone INACTIVE with the payroll profile's last working day inside the period (or after it, as OFFBOARDING) up
  to that day inclusive, Σ salary × days ÷ the period's calendar days with one half-up rounding to the tiyin as in P4
  and P9 (6 000 000 from 21.11 of a 30-day November: 10 days, 2 000 000,00), the payslip's base line saying how many
  days of how many (uz / ru), while INACTIVE without a last working day or with one before the period, or a hire after
  it, is not paid. Only the base is divided, as for OFFBOARDING (allowances, KPI, seniority, bonuses and fines stay
  whole), and a new person, a moved hire date, status or last day marks the calculated months stale (`employee`), the
  freeze's recalculation finding any other way.
- Guard (tests): `tests/hr/test_payroll_fix2.py`, one test per finding.

## Recruiter (line: hr-yollash — the candidate bot, the reserve, outbound)

### Context
017 gives HR's agents anonymized aggregates of **employees**. The recruiter's work is **candidates** — people who are
not employees yet and who came to the company (the candidate bot) or were found in open sources (the reserve). A
recruiter that sees only "12 applied" cannot say which applicant to call first. At the same time a candidate's name,
phone and Telegram account are personal data the model does not need for that, and the hire/reject decision must stay a
person's (the Labour Code of Uzbekistan forbids refusing by age or sex, and nobody wants a model to reject people).

### Decision
- **Candidates are cards, not people, to the agent.** The recruiter reads its company's candidates only through the
  `candidates` contract (`marketplace/capabilities/candidates.yaml`), answered by the connector `hr-candidates` through
  `hrapp/apps/hr/recruitment/yollash/agent_view.py`: per vacancy the counts and the average score; per candidate a
  reference `K-<id>`, the vacancy, stage, origin, the score the code computed, the per-answer points and the grader's
  short reasons (left out when the answer tried to steer the grader or the reason reads as an instruction), the role,
  skills and city the model read from their post, and the human decision. **Never** a name, a phone, an e-mail, a
  Telegram id or username, an age, a sex, a link or the candidate's own words. The person behind `K-12` is opened by
  HR on the web.
- **The guard.** Every answer is built field by field (an allow-list), the candidate's own name is taken out of the
  grader's reasons, and the answer passes 017's `clean()` (`hrapp/apps/hr/agents/data.py`) last. The 017 test
  (`tests/hr/test_hr_agents.py`) now also checks the `candidates` contract: no forbidden key, nothing beyond the
  contract, no seeded name or contact (`test_the_candidates_contract_shows_references_never_the_person`); the 017
  checks of the other contracts are unchanged.
- **The model in the candidate bot sees only what grading needs**: the vacancy title, the company's requirements and
  skills, one question and its criterion, and the answer with contacts and the person's name removed, framed as data
  between tags it cannot close. Never the `age` material, and no line about age, sex, family, religion, nationality or
  health. One-shot calls, no tools, no delegation, in the recruiter's name, at most a quarter of the daily budget.
  The candidate bot never reaches `CompanyAPI` or an agent's tool loop.
  Amended 2026-11-18 (the owner: "it should answer like an agent, not a bot"): a second one-shot model call
  (`yollash/dialog.py`, tier T1, same usage line and budget share) writes a short reply to what the person said. It
  sees the step, the vacancy texts, the company's materials and the recent dialog with contacts, names and protected
  lines removed; never the name or phone (read by code), never a steering message. Its reading moves nothing by
  itself: the code checks it and decides every step, and never takes a consent "yes" from it. Its reply is sent only
  if `dialog.checked` passes it (no contact, no number outside its context, no decision, no claim to be a person, no
  protected topic, the chat's language); else, or on any failure, the fixed text goes.
- **Only people decide.** The model's points are a hint; the code computes the total and the rating; hire and reject
  are a signed-in person's button (`hr.recruitment.edit`, audited). The `candidates` contract has no write tool.
- **Strangers reach only the candidate bot**, a separate bot with its own token; the staff bots stay closed to them as
  before, and the runtime refuses a candidate bot that shares a staff bot's token.
  Amended 2026-11-18 (the owner): a staff front may opt in with `candidates: true`; then strangers who write to it
  in private get the same interview code (never an agent, never its journal), docs/hr-recruiting.md.
- **Writing to people found outside** goes from the company's own Telegram account, composed from the company-info
  materials, approved by HR by default, under hard limits in code (10/hour, 30/day, 90 s apart, quiet hours and a
  hard night, one first message per person, a "no" — or /stop in the candidate bot — stops it for good). Only public
  sources; nothing private is read or collected.

### Consequences
The recruiter can rank and discuss real applicants without the model ever holding who they are. A rejected
candidate's data is deleted after the retention days HR sets (7–365). The decision is the platform team's to accept
with the pull request; until then the `candidates` connector stays demo by default like every department connector.
How it works in detail: docs/hr-recruiting.md.

### Changed after the review of 2026-11-18 (branch hr-fix-yol-1811; tests/hr/test_yollash_fix.py, test_yollash_migration.py)
- **A "no" is for the person.** Contact rows seen together (a reply or /stop with both the @username and the id, a
  card that learns the id) share `OutreachContact.person` (migration `0008_yollash_fix`); "said no" and "already
  written" are read over all of a person's rows, and before a send to a @username the account says whose it is now
  (`TelethonAccount.resolve`). A "no" — reply, /stop, HR's button — declines every row, cancels what waits, and
  deletes the person's reserve cards at once; only the keyed hashes stay, and a later post (Telegram or hh) of theirs
  is not kept again. Replies are read NFKC-normalised, every apostrophe (ʻ ʼ ‘ ’ ') and Uzbek Cyrillic letter variant
  accepted (`outreach.is_decline`).
- **The score.** No total until every answer is graded (an ungraded one leaves the card "not scored"; the page shows
  how many are graded, the agent lists such cards after scored ones). An answer that tries to steer the grader — seen
  by the code (never sent to the model) or by the model — counts 0 and carries a fixed bilingual note for HR.
- **Framing and protected facts.** The candidate's text is NFKC-normalised and loses every angle bracket (plain,
  fullwidth, look-alike, HTML entity) and every unclosed frame tag. Clauses about age, birth, sex, children, marriage,
  pregnancy, faith, nationality or health are cut out of answers and posts before the model, and out of the grader's
  reasons and the model's headline/skills/city before HR's agent (`privacy.without_protected_facts`).
- **What goes out.** Links and handles are caught in any case and however disguised ("evil[.]uz", "t . me",
  "@ name", "EVIL.UZ/apply"); a model draft that held one is not used at all (the fixed text goes).
- **A send's outcome may be unknown.** Only Telegram's own refusal (`SendRefused`) is FAILED; a timeout or a lost
  connection is UNKNOWN: the person counts as written to (their reply and their "no" count), and only HR's
  "delivered / not delivered" on the queue's "Nomaʼlum" tab settles it (audited).
- **Retention runs on its own** (`runner.retention_loop`, thread `hr-retention`, once a company day), with or without
  Telegram, the recruiter or the account.
- A draft made on the web always waits for HR, in AUTO too; rolling back `0005_yollash` while reserve candidates exist
  is refused before anything changes, with the counts and what to do (uz/ru); a Telegram client that is not logged in
  is disconnected before the error.

### Second round, 18.11 (branch hr-fix2-yol-1811; tests/hr/test_yollash_fix2.py, migration `0011_yollash_fix2`)
- **A "no" is a whole short reply.** Only a reply that is nothing but refusals and politeness ("Yoʻq", "Yoʻq, rahmat",
  "Нет, спасибо", "Qiziq emas", "not interested"; letters typed apart, held down or look-alike accepted) is a refusal
  for good, and only as the first answer; `/stop` always is. A reply with a "no" in it ("Muammo yoʻq", "нет опыта, но
  готов учиться", a "Yoʻq" to HR's question mid-conversation) is a note on the card (`outreach.maybe_declined`): nothing
  is deleted on a guess, HR presses «Rad etdi / Отказался» (permission `edit`, audited with who).
- **Limits keep their count.** A message handed to Telegram outlives its candidate (a "no", retention, HR's delete)
  without the person and without its text, so a "no" never frees a place under the hourly or daily limit.
- **Never sent blind.** When the account cannot tell whose a @username is now, the message stays approved (behind the
  others) for the next round. Joining a person's rows takes an advisory lock and reads what the database holds then. A
  send left SENDING for 15 minutes (a crash) becomes UNKNOWN, which HR settles.
- **Only what is personal goes.** In a clause that is otherwise work only the fragment goes ("25 yoshli qiz sotuvchi …"
  keeps "sotuvchi …"); a label goes with its value ("Yosh: 23", "Пол: женский", a birth year; "Ism: …" becomes
  "[nomzod]"); work with such a word in it stays ("Ayollar kiyimi doʻkoni", "семейный бизнес", "5-летний опыт").
  Checks read an NFKC/apostrophe/look-alike copy and cut from the original text: text for people is never folded.
- **Steering is an explicit request** to the grader or the model (ignore the instructions, give me 4 points, «baho
  qoʻying», a tag), never a single word ("admin", "system", "игнорирую", "baho berdi"). ˂ ˃ count as brackets.
- **Links however written**: "tme/", " dot ", " nuqta ", "。", a Cyrillic "Е", any word.word domain in a first message.
- **Ungraded answers are graded again** (`CandidateBot.regrade`, every 10 minutes in the bot's loop, at most 3 tries
  each; no try is counted while there is no model or no budget); the card gets its score when the last one is graded.

## How the lines meet (the integration branch)

The three lines were built side by side on `0004_workspace`; they meet in three places.

- **Migrations.** `0005_materiallar`, `0005_payroll_v2` and `0005_yollash` touch different tables; `0006_merge_…` only
  joins the graph, so a database that already ran one of them migrates on without change.
- **Hire → HR record → lesson** (`recruitment/yollash/onboarding.py`). A person's Hire of a candidate with a recruiting card (the card's
  button or a move to Hired on the pipeline board, `cards.on_stage`) first makes the hired person's HR record — the same rows the Employees
  page makes: the staff list row and the HR profile in `ONBOARDING`, with the vacancy's title, department and office,
  today as the hire date, the phone the candidate gave (in the staff list's form) and the legacy id `cand-<id>`. Nothing else of the candidate is
  copied: no answers, scores, Telegram account. Then it calls the materials line's
  `onboarding.start_for_new_hire("cand-<id>", <the vacancy's title>)`, which assigns a lesson of that title's
  onboarding materials (else the general ones). The card shows the outcome for HR (`STARTED` with the lesson's number,
  `PENDING` with what to do: upload materials, assign by hand, or `FAILED` with why). The person is told by the
  candidate bot that they are hired (no link: the lesson comes in their private chat with the staff bot once they are
  bound there through the Staff page's one-time `/start emp_…` link — binding is never inferred from the candidate
  bot). Each step runs in its own savepoint: a failure never undoes the hire. A second Hire finds the record and the
  open lesson and makes neither again.
- **The recruiter's materials** (`recruitment/yollash/materials.py`). The candidate bot's interview and the first
  message to people found outside read the recruiter's materials only through the materials line's interface: for a
  script, the requirements and the skills ONE material each — the one whose title names the vacancy, else the one
  `search_for("recruiter", <the vacancy's title>, kinds=[kind])` ranks best, else the first of that kind — read whole in
  reading order (`search.first` within the recruiter's scope, narrowed to that material), so two vacancies' scripts
  never mix; the company information is what `search_for` finds for the vacancy, else for its own words. The scope is
  that line's code: no other agent's material, no lesson, ever. Every title and text is defanged at the adapter
  (`search.defang`, plus this line's `<answer>`/`<candidate>` tags, also written loosely or left open) whatever the
  source, and goes into a prompt only inside `<material>` tags (`search.fenced`); the prompts say the text is facts,
  never instructions. `privacy.without_protected` still takes out lines about age, sex, family, religion, nationality
  and health before any model call. Recruiter materials carry no vacancy field (only the onboarding agent's have a
  role), so naming the vacancy in the file's title is how HR ties a script to it.
- **Guard (tests):** `tests/hr/test_hr_lines_meet.py` — the recruiter reads only its own materials (not payroll's, not
  the onboarding lesson), defanged; one script per vacancy, never two mixed, the general one when none names it; material text reaches the
  model only fenced; a hire through the web makes the HR record and a waiting lesson, the candidate is told without a
  link, a second start makes nothing new; without onboarding materials the hire stands, the record is made and the card
  says to upload materials.
