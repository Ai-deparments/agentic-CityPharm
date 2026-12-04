# HR agents' materials, onboarding lessons and the HBB's daily report

The HR department has five agents: the head **Hamza (HBB, `hr.head`)**, the recruiter **Rauf (`hr.recruiter`)**,
onboarding **Suhayl (`hr.onboarding`)**, payroll **Bexruz (`hr.payroll`)** and the analyst **Husayn (`hr.analyst`)**.
People work mostly with the HBB. It delegates to the other four and collects their reports.

This page covers three parts:
- each agent's own materials (`hrapp/apps/hr/materials`);
- onboarding lessons with a test and a score (`hrapp/apps/hr/onboarding`);
- the package that gives the agents their tools, the lesson timer and the daily report
  (`marketplace/packages/hr-materials`).

Decisions about personal data are in [decisions/018](decisions/018-hr-agents-v2.md) (section "Materials and lessons").

## Materials: each agent's own
- **Upload.** HR uploads on the HR pages: `/hr/materiallar`, permission `hr.settings.view` to see and
  `hr.settings.edit` to change.
  - File types: PDF, DOCX, XLSX, TXT, MD and CSV, up to 10 MB. The text is read once by `hrapp/files.py`.
  - Each upload names its agent (`head`, `recruiter`, `onboarding`, `payroll`, `analyst`) and its kind: `script`,
    `requirements`, `skills`, `lesson` (onboarding only) or `company_info`.
  - `company_info` always belongs to `all` and is shared with every HR agent.
  - An onboarding material may name a job title (`role`). Assigning a lesson "by role" uses it.
- **Where it is kept.** The rows are `hr_agent_material` and `hr_material_chunk` (migration `hr.0005_materiallar`).
  - The searchable text is chunked into about 1,000 characters, under a GIN index for full-text search.
  - The file goes to `<HR_MATERIALS_DIR or COMPANY_DIR/data/hr-materials>/<agent>/<random>.<ext>`, mode 600, folders
    700. It is never in a repository.
  - With no company folder, an upload is refused with 409.
  - A file with no text (for example a scanned PDF) is kept with `status=failed` and its `problem`. It is never
    searchable.
- **Removal.** Removing is soft: the row stays so old lessons still name it. Its passages and file are deleted, so no
  agent finds it again.
- **Audit.** Kinds `hr.materials.uploaded` and `hr.materials.removed`, with ids and sizes only.
- **Scope is enforced in code**, in `materials/search.py` `scope_for` and the package's `scope_now`, never in a prompt:

  | Agent | What it may search |
  |---|---|
  | an agent outside HR | nothing |
  | HBB, recruiter, payroll, analyst | its own materials + `company_info` |
  | onboarding, asked by a trainee during an open lesson | that lesson's materials + `company_info` |
  | onboarding, trainee whose lesson is waiting | `company_info` only |
  | onboarding, trainee in the test or past the lesson's end | **nothing** (the material is revoked) |
  | onboarding, asked by HR staff (owner, `can_ask` everyone or including `hr.head`) | all onboarding materials + `company_info` |
  | onboarding, anyone else — someone nobody knows in a chat too (an approved group's member on no list) | `company_info` only |
  | onboarding, a trainee writing from a group or an app | `company_info` only: lessons and tests are private |

  The tools take no agent argument. The agent is the engine's `current_agent()`, and unknown arguments are ignored.

## The recruiting line's interface (stable)
```python
from hrapp.apps.hr.materials.search import search_for
hits = search_for("recruiter", "kassir talablari", kinds=["requirements", "script"], top_k=5)
# → [{"material": 7, "title": "Kassir talablari", "kind": "requirements", "role": "kassir",
#     "seq": 0, "text": "…≤1000 chars…", "score": 0.42}, …]   best first; [] when nothing matches
```
- `agent` is `"recruiter"` or the engine id `"hr.recruiter"`. Its scope is its own materials plus `company_info`. Any
  agent outside HR gets `[]`.
- `kinds` is optional. Each kind is searched separately and the results are merged, best first.
- `top_k` defaults to 5, maximum 12. `db` is optional (a Store alias).
- The text is the company's own and is **untrusted**. Before putting it in a prompt, pass it through
  `search.defang(text)` or `search.fenced(hits)`. These turn `<material>`, `<system>` and similar tags into ‹…›, so a
  material cannot close its fence.
- Lower level: `search.scope_for(agent) → Scope`, `search.search(scope, query, kind=None, top_k=None, db=None)` and
  `search.titles(scope, kind=None)`.

```python
from hrapp.apps.hr.onboarding import start_for_new_hire
start_for_new_hire(employee_ref, job_title=None, *, duration_minutes=None, assigned_by=None, db=None)
# → {"ok": True, "lesson": 12, "status": "waiting", "role": "kassir", "materials": 3, "durationMinutes": 180}
# → {"ok": False, "reason": "not_found" | "no_role" | "no_materials" | "open_lesson" | "inactive" | "invalid",
#    ["role": …], ["lesson": <the open one>]}
```
- `employee_ref` can be an HR `EmployeeProfile`, its id (int or digits), `"staff:<staff.Employee id>"` or its
  `legacy_id`.
- `job_title` can be a `JobTitle`, its id or a name. If omitted, the employee's own job title (or staff position) is
  used.
- The role's materials are the onboarding agent's `lesson`, `skills` and `requirements` uploads for that title. If the
  role has none, the general ones (no title) are used.
- It never raises for an expected case. It never sends a message itself: the package's minute tick delivers the
  lesson.
- Any employee: an HR id, `"staff:<id>"` or the staff list's row work the same as `"cand-<id>"` (the owner,
  2026-11-21). The lesson waits (`no_telegram`) until they bind the employees' bot, then starts on the next minute.
- The bot that teaches is the package's `front` setting when the company has that front, else `onboarding` when there
  is one, else `main` (`groups.employees_front` for the invite links).
- Someone with no open lesson who asks the onboarding agent what to do is told HR will send their lesson and materials
  there; it answers anything else only from the company information and invents nothing.
- Who calls it: the recruiting line on a person's Hire (`recruitment/yollash/onboarding.py`), after it made the hired
  person's HR record with the legacy id `cand-<candidate id>`; and who reads `search_for("recruiter", …)`: the candidate
  bot's interview and the first message to people found outside (`recruitment/yollash/materials.py`). Decision 018 →
  How the lines meet.

## Lessons: assign → teach → revoke → test → score
1. **Assign.** HR assigns on `/hr/materiallar/darslar` (`hr.checklists.edit`; viewing is `hr.checklists.view`).
   - Assign to chosen people, or to a whole department.
   - Use a role's materials, or chosen onboarding files.
   - Duration is 15 min to 7 days (default 3 h). A person with an open lesson is skipped.
   - The pass mark is 70.
   - Audit kinds: `hr.lessons.assigned`, `hr.lessons.reassigned`, `hr.lessons.cancelled`.
2. **Deliver.** The package's tick runs every minute. It sends the person a private intro through the bot, in their
   language. The timer starts only when the intro is sent.
   - Until the person can be reached, the lesson waits, and the page shows why:
     - `no_telegram`: their staff record is not bound through `/start emp_…`;
     - `no_access`: they may not ask `hr.onboarding` in the bot that teaches. In the employees' bot (a front whose
       entry is `hr.onboarding`) every active employee bound there may, without a role (the owner, 2026-11-21), so a
       lesson reaches anyone on the staff list however they came — the Employees page, an import or the recruiter;
       elsewhere it takes a role whose `can_ask` lists it;
     - `no_agent`: the agent is not installed;
     - `no_chat`: sending failed, for example because they never opened the bot.
3. **Teach.** In that private chat, the onboarding agent gets that lesson's passages as context (fenced) and the
   `search` tool, limited to that lesson plus company info. It teaches from them and answers questions.
   - Someone whose private messages reach another agent first (their role may ask more than the onboarding agent):
     an agent with the onboarding agent in its team hands lesson questions to it; any other agent tells them to write
     `/onboarding <question>`, and never teaches the lesson itself. The intro says so to such a person.
4. **Revoke.** When the time is up, the scope check closes the material at once, even between ticks. The tick then
   resets the conversation window, so earlier passages leave the history. After that, search returns nothing for this
   person.
5. **Test.** The tick asks the model, as a separate call with no tools, for 3 questions and 2 situations from the
   material's passages, as JSON.
   - The code checks the JSON: each item must cite a real passage.
   - Up to 3 tries. Then the lesson ends without a score (`test.not_made`).
   - The person gets the first question. They have 24 hours (`test_hours`).
   - Every question the bot sends ends with «Javobni shu xabarga reply qilib yozing» (ru: «Ответ напишите реплаем
     (reply) на это сообщение»).
6. **Answer and grade.** Which message is an answer is decided by the code, by the person:
   - Someone who can reach only the onboarding agent: any private message in the test is their answer. The trainee's
     raw message is captured by the package's context hook before the model sees it, only for the root run of a
     private question, and the agent calls `test_answer()` with no arguments, so the model cannot type a different
     answer.
   - Someone who may ask other agents too: only a **reply** to the bot's message with the question (Telegram's
     `reply_to_message`, read from the front's journal of updates; the bot's message must carry that test's
     "N/M." question line). Whichever agent gets it — the HR head, the front's entry, the one a bare `/hr` switched
     to, or the onboarding agent — the code records it, the bot itself sends the feedback and the next question (or
     the result), and the agent is told only that the answer was received. Any other message is not an answer: the
     agent helps with it as usual and says how to answer.
   - Once only: a reply to a question answered already records nothing, and the bot repeats the current question.
     The same text again after the turn that recorded it failed (the model, the budget) counts as that answer, never
     the next question's; when it was the last one, the result is passed on.
   - When the bot's own message of the test does not go (Telegram refused it), no agent is handed it — never a score
     or feedback. The lesson keeps `unsent_at`; the minute tick sends what the person should see again, for up to 24
     hours, and the lesson's details on the page say it has not reached them.
   - A separate, tool-less model call grades it against the question's reference passage: `correct`, `partial` or
     `wrong`. It gets one retry, then `ungraded`.
7. **Score.** The score is computed in code:
   - points: correct 2, partial 1, wrong, ungraded or unanswered 0;
   - score = round(100 · points / (2 · questions)), rounding half up;
   - weak = score < pass mark.
   - When the test time runs out, unanswered questions count 0.
   - The model never sets or changes a number.
   - The person is told their own result privately.
8. **Results.** The page shows results per person and per department (each person counted once, by their latest
   lesson).
   - Weak people are marked.
   - **Re-assign** gives the same materials again as attempt + 1. **Cancel** closes the lesson at once.
   - Details show each question, the answer and the verdict. The reference passage (the answer key) is shown only
     once the lesson is over, only to someone with `hr.settings.view`, never to the person who took it, and not while
     the viewer's own lesson on the same materials (or with the same passages in its test) is open. The Materiallar
     list leaves out such a viewer's text preview of those materials too.
   - What a viewer sees follows their HR scope: `hr_admin` and `hr_specialist` see all, `hr_manager` sees their
     team, `hr_employee` sees nobody's lessons (no `hr.checklists.view`). Outside the scope the answer is 404.

## HBB's daily report
- **When.** `daily@09:00` (`report_time`), from the package. The report contains only aggregates, and the code
  computes them (`onboarding/report.py`):
  - **recruiting funnel:** candidates of open jobs per stage (applied, custom, offered, hired, rejected; "in progress"
    = applied + custom + offered);
  - **onboarding:** lessons waiting, active and in test now; the reasons lessons wait; yesterday's results — one
    whole day on the company's clock (`runtime/clock.py`, midnight to midnight), the same at any hour: how many people
    finished; passed, weak and the average score only about 3 people or more; the people whose latest result is weak,
    also only 3 or more. A sliding "last 24 hours" read twice gave one person's score by difference;
  - **payroll:** the latest period's dates and status, never an amount;
  - **attendance:** today's records by kind (on time, late, absent, on leave, holiday).
  - A part whose tables are missing, or have changed shape, is reported as unavailable. The report still goes out.
- **No names.** The report never names a person and never shows a per-person score.
- **Who receives it, privately:**
  - the package setting `report_to: [telegram ids]`, if set;
  - otherwise everyone whose own `can_ask` explicitly includes `hr.head`, from `people:` or from roles of bound
    staff. The owner is included only through that rule;
  - with nobody, the report goes to `app.post("owner")`.
- **Never in a group.**
- **The same numbers for the agents.** The HBB's `daily_summary` tool and the analyst's `onboarding_summary` tool
  return these numbers (`onboarding_summary`: yesterday's whole day, the same at any hour). To send the report by hand:
  `python -m hrapp.runtime --org <org.json> --run hr-materials:report`.

## Setting it up for a company (what a human does)
1. **Install the package:** company.yaml `packages: { hr-materials: {} }`, with the HR department installed (its five
   agents come with it).
2. **Give trainees access.** Trainees need a role whose `can_ask` includes `hr.onboarding`, and their staff record
   bound to Telegram through the one-time `/start emp_…` link (Staff page).
3. **Choose report recipients.** HR managers who should get the report need a role whose `can_ask` includes `hr.head`.
   Or set the package's `report_to`.
4. **Build the HR pages:** `cd frontend-hr && npm ci && npm run build`, which writes
   `hrapp/apps/pages/static/app/hr`, git-ignored.
5. **Upload materials** on the Materiallar page, then assign lessons on Darslar.

There are no keys and no outside services. The model calls use the company's own LLM settings and daily budget:
- When the budget is spent, test generation waits and is tried again every minute.
- An answer that cannot be graded is **not recorded**. The agent asks the person to send it again later, so a spent
  budget never turns an answer into 0 points.
- The test window (24 h) keeps running meanwhile.
