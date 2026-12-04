# Attendance by check-in

Staff never type a command. Before each person's own start the bot writes to them privately with one button,
**✅ Keldim**; they prove they are at work by sharing a Telegram **live location** within their branch's radius, and at
their end time a **🏁 Ketdim** button checks them out. The marks are kept in the company's own database, each person's own
schedule says who was on time, late, absent or off, and the numbers are computed by the platform, not guessed by an AI.
Every evening the day's report is posted to the group, and the HR agents answer from the same records as they would
from Verifix or Hikvision.

It replaces the usual workaround — people writing "keldim" / "ketdim" in a chat, someone copying that into a
spreadsheet, and an AI reading the spreadsheet — and needs no device: no selfies, no tracking all day, and no position
is ever kept.

## Switching it on

1. Install the package and connect HR's agents to it (the company's attendance system becomes the check-in bot):

   ```bash
   ./bin/agentco add checkin --mode real      # = packages: attendance-checkin, connectors: attendance: {use: checkin, mode: real}
   ./bin/agentco restart
   ```

2. **People.** On the **Staff page** ([staff.md](staff.md)) each person has their working hours and branch, holds a role
   with **Attendance** (**Manage → Roles**, e.g. "Xodim") and has their Telegram bound (**Invite to Telegram**: they
   open the link and press Start — after that the bot can write to them).
3. **Branches.** On the Staff page, **Branches**: each branch's **position** (coordinates or a Google / Yandex Maps link)
   and its **radius** (below). Without any branch position the bot checks no location: the buttons alone count, as
   before.
4. Optional: a Telegram group with the board and the evening report — approved for a department (usually HR, see
   [fronts.md](fronts.md) → Groups) with attendance switched on: **Manage → Groups → Turn on: Attendance**, or

   ```bash
   ./bin/agentco groups feature -1001234567890 --feature attendance                     # on
   ./bin/agentco groups feature -1001234567890 --feature attendance --branch Chilonzor  # on, for one branch
   ./bin/agentco groups feature -1001234567890 --feature attendance --off               # off (settings kept)
   ```

   In company.yaml it is the group's `features:`:

   ```yaml
   groups:
     - {chat: "-1001234567890", title: Chilonzor xodimlari, status: approved, department: hr,
        features: {attendance: {branch: Chilonzor}}}
   ```

   A company with several branches gives each branch its own group with its `branch`: that group's evening report
   lists that branch's people. A group without a branch covers everyone.

The running bot applies a change at once; a restart is needed only for a new report time.

## How staff check in

What an employee sees, in their own language (the Staff page's **Bot language**, or `/til` in the bot):

1. **08:00** — a private message from the bot: `⏰ Ish boshlanishiga 60 daqiqa (09:00). Kelganingizda ✅ Keldim ni
   bosing.` with the button **✅ Keldim**. **08:55** — the same with `5 daqiqa`. No reminder once they have checked in,
   none on their days off, holidays or leave (`remind_before: [60, 5]`).
2. They arrive and press **✅ Keldim**. The bot answers in one short message how to share a live location — Telegram
   does not let a bot start one: **📎 → Joylashuv → Jonli joylashuvni ulashish → 15 daqiqa**. The bot waits 20 minutes
   for it (`session_minutes`). Sharing a live location without pressing anything works too, from 2 hours before their
   start until their end.
3. The live location arrives (and Telegram sends its updates every few seconds):
   - **inside** the branch's radius: `✅ 08:57 · Chilonzor` (late: `✅ 09:12 · Chilonzor · 12 daq kechikish`) and
     `Joylashuvni ulashishni to'xtatishingiz mumkin.` — they can stop sharing; the rest of it is ignored;
   - **outside**: `Siz Chilonzor filialidan 1,2 km uzoqdasiz — belgilanmadi.` — at most once a minute, nothing
     recorded; the bot keeps listening while they walk in;
   - **not precise yet** (the phone's accuracy is worse than the radius, or unknown): `📡 Joylashuv hali aniq emas
     (±45 m) — belgilanmadi.` — the bot waits for a better fix (near a window or a door it comes faster);
   - a **one-time location** (📎 → Joylashuv → send my current/any location) or a forwarded one is refused: it can be
     any point on the map;
   - **two branches** the same distance away (two shops in one mall): one tap on the branch they are at — unless one of
     them is their own branch, which is taken.
4. **18:00** (their end) — if they are still checked in: `🏁 Ish vaqti tugadi (18:00). Ketayotganingizda 🏁 Ketdim ni
   bosing.` with **🏁 Ketdim**. One tap: `🏁 Lola Saidova: ketdi 18:04 · bugun 8 soat 52 daq`. (With
   `verify_checkout: true` the check-out asks for a live location too.)
5. With `daily_summary: true`, once their day is over: `📋 Bugun: 09:12–18:04, 8 soat 52 daq (12 daq kechikish)`.

Going out for lunch and back is 🏁 then ✅ again (the hours count both parts). A night shift (22:00 → 06:00) stays one
working day: the check-out belongs to the day of its check-in. Someone who forgot to check out: the day shows "no
check-out" and counts no hours for it; the next morning's ✅ works normally (a check-in older than 16 hours is no
longer open).

What HR sees: the evening report in the group, the HR agents' answers ("Bugun kim kechikdi?"), and — where a question
needs it — which branch each person checked in at. Not where anyone was.

## The radius: how far still counts

Each branch has its own radius (Staff page → Branches, 10–1000 m, 50 by default). Phones are not exact: outdoors GPS is
usually 5–15 m off, **indoors often 10–40 m**, worse in basements and between tall buildings.

| Where | Radius |
|---|---|
| a small street shop, a kiosk | 20 m |
| an office or a café | 30 m |
| a shop inside a mall, a market | 40–60 m |
| a warehouse, a big yard, a factory | 80–150 m |

Too small, and people standing inside are told they are "not precise yet" or outside; too big, and someone across the
street counts. Start with the table, and widen a branch whose people often wait for a fix.

**The rule, in code:** a position counts at a branch when its distance from the branch's point is **within the radius**
**and** the phone's own accuracy (Telegram's `horizontal_accuracy`) is **within the radius too**. Without an accuracy,
or with one larger than the radius, it never counts — the bot waits for a better fix. Every active branch with a
position is checked; within several, the nearest; two within 10 m of the same distance: the person's own branch, else
they choose with one tap.

## The group board and the commands (a fallback)

The group board stays, for the evening report and for companies without branch positions:

- **/davomat** (or /attendance) in a group with attendance on posts the board with **✅ Keldim** and **🏁 Ketdim**.
- **/keldim** (/checkin) and **/ketdim** (/checkout) do the same as the buttons, in the group or in a private chat. The
  reminders never mention them: staff only press buttons.
- With location check-in, a group cannot see where anyone is: ✅ in the group sends the person the instructions in their
  private chat (`📍 Lola, shaxsiy chatga qarang…`) and records nothing until their live location arrives there.
- A press marks **only the person who pressed**: nobody can check in someone else. The time is when the bot received
  it (or, with a location, the moment of the position that proved it), on the company's clock.
- Pressing ✅ while checked in is refused ("you checked in at 08:57"); 🏁 without a check-in is refused; a second 🏁 is
  refused.
- In a private chat people can use the bot for this unless the company turns it off (`private: false` — which also
  turns off location check-in and the reminders): someone who holds roles only when one of them gives Attendance (an
  "Xodim" whose only role is that uses the bot for nothing else: [permissions.md](permissions.md#roles)); someone with
  no role, when they are in `people:`.
- **Without branch positions** (or `verify: none`, or a branch listed in `button_only`): the buttons alone count, in
  the group or privately. Group members who are not in `people:` and not on the staff list can check in this way too:
  recorded by their Telegram account and shown by their Telegram name, "not on the staff list", until HR adds them.

## Who is expected at work

The people HR keeps on the **Staff page** ([staff.md](staff.md)) who hold a role with the feature **Attendance**
(**Manage → Roles**, [permissions.md](permissions.md#roles)): "Xodim", "Rekruter" … Each one's working hours (from, to,
days off), branch and the bot's language are on their record there — no hours of their own: the default below — and
their reminders, locations and presses go through the Telegram account bound to them. Someone marked as left, or whose roles do not give Attendance, is not
expected. HR changes it on the page; the running company reads it every time (no restart).

## Hours have a history: the past keeps its hours

Every day is counted with the hours **in force that day**, never with today's. A person's hours are kept with the day
each applies from ([staff.md](staff.md#working-hours)): lateness, absence, the shift shown and the reminders of a day all
use the hours of that day.

- Lola came at 09:30 on Monday under 09:00–17:00: 30 minutes late. On Wednesday HR moves her to 10:00–18:00. Monday
  stays 30 minutes late in `attendance_day`, `attendance_period` and the reports; on Thursday 10:20 is 20 minutes late.
- A change dated ahead (next Monday) changes nothing before that day: the reminders still say 09:00 until then, and
  from that Monday they come before 10:00. `work_schedules` lists it under the person's `changes`.
- A **correction** dated back (at most 62 days) recounts lateness from that day on — and only from it. The Staff page
  and the agent's approval request say so before anything is saved.
- The **default** below has a history too (the package's own table `checkin_default_hours`): when the running bot sees
  `default` changed in company.yaml, the new default applies from that day (the company's clock); earlier days keep the
  default they had. The first one recorded covers every earlier day. A change made while the runtime was stopped takes
  effect from the day it starts again. (The deprecated `staff:` list's own hours have no history.)

HR can also ask the HR agent ("Aziz Karimovni 10–18 ga o'tkaz"): the change waits for a person's approval with its exact
preview and is made once approved ([staff.md](staff.md#working-hours)).

```yaml
roles:
  xodim: {name: {en: Employee, uz: Xodim}, can_ask: [], features: [attendance]}
```

The package's own `staff:` list below is **deprecated**: it is read only while no role gives Attendance (companies that
set check-in up before roles). Once one does, `staff:` is ignored, and `work_schedules` says so.

## Schedules

The default schedule, the company's holidays and the rest are the package's settings in company.yaml. The owner or HR
edits them there; the running company reads them again when the file changes (no restart). A new `default` applies from
the day the bot sees it; earlier days keep the default they had (above).

```yaml
packages:
  attendance-checkin:
    config:
      report_time: "19:00"          # the evening report (company time); "" = no report; a change needs a restart
      grace_minutes: 5              # late only after 5 minutes past the person's start
      private: true                 # check in in a private chat with the bot (location check-in and reminders need it)
      verify: location              # location | none: ✅ counts only with a live location within a branch's radius
                                    # (while any active branch has a position)
      verify_checkout: false        # true: 🏁 needs a live location too
      button_only: []               # branches whose people check in with the button alone, e.g. [Ombor]
      session_minutes: 20           # how long the bot waits for the live location after ✅ (5–60)
      remind_before: [60, 5]        # private reminders before each person's start (minutes); [] = none
      remind_checkout: true         # the 🏁 reminder at each person's end, while they are checked in
      daily_summary: false          # each person's own day, privately, once it is over
      default:                      # everyone without a schedule of their own
        start: "09:00"
        end: "18:00"
        days_off: [sun]             # mon tue wed thu fri sat sun (or dushanba … yakshanba)
      holidays: ["2026-12-31", "2027-01-01..2027-01-02"]
      keep_days: 730                # marks are kept two years, then deleted every night (0 = for ever)
      staff:                        # DEPRECATED: read only while no role gives attendance (see above)
        - {name: Aziz Karimov, telegram_id: 111111111, branch: Chilonzor, start: "08:00", end: "17:00", days_off: [sat, sun]}
        - {name: Malika Yusupova, telegram_id: 222222222, branch: Chilonzor, leave: ["2026-11-01..2026-11-14"]}
        - {name: Jasur, branch: Yunusobod}          # his telegram_id comes from `people:` (same name)
        - {name: Bobur, telegram_id: 333333333, start: "22:00", end: "06:00"}   # a night shift
```

- Write times in quotes (`"09:00"`).
- **Late**: the first ✅ of the day more than `grace_minutes` after the person's `start`; the minutes are counted from
  the start (09:12 with a 09:00 start and 5 minutes' grace = 12 minutes late).
- **Absent**: a working day with no ✅. Before a person's start (plus the grace) they are "not started yet", not absent.
- **Off**: a weekly day off, a company holiday, or the person's `leave` (dates, or `from..to`). Someone who comes on a
  day off is counted present, without lateness.
- **Hours**: the time between each ✅ and the 🏁 after it.
- Only the people expected at work can be absent. Others who check in are counted with the default schedule, "not on
  the staff list".

**Adding someone who already checks in.** Their marks are kept by Telegram account, so adding them later names their
earlier days too. HR finds who checks in without being expected by asking the HR agent ("who checks in but is not on the
staff list?") or on the server: `python -m agentco.runtime --org build/<id>/org.json --run attendance-checkin:unlisted`.
Then HR adds them on the Staff page, binds their Telegram (Invite to Telegram) and gives them a role with Attendance
(with the deprecated `staff:`: add `{name: …, telegram_id: …}` there).

## The evening report

Every day at `report_time` the bot posts the day to each group with attendance on, in the company's language:

```
📋 Davomat · 15.10.2026 · Chilonzor
Keldi: 2 · kechikdi: 1 · kelmadi: 1 · dam olishda: 1

⏰ Kechikdi
• Malika Yusupova — 41 daq kechikdi · 09:41 · hali ishda
❌ Kelmadi
• Dilshod
✅ Vaqtida keldi
• Aziz Karimov — 08:02–17:02 · 9 soat 0 daq
🌴 Dam olishda: Kamola (ta'til)
```

A group whose people were all off and nobody checked in (a Sunday) gets nothing. To see a day's report on the server:
`python -m agentco.runtime --org build/<id>/org.json --run attendance-checkin:report 2026-10-15 [branch]`.

## HR and the owner

The HR department's agents (the head, the analyst, payroll) read the same records through the attendance contract —
exactly as they would read Verifix or Hikvision:

- `attendance_day` — one day: each person's arrival, departure, status (present / late / absent / off), minutes late,
  their schedule that day, hours; by branch.
- `attendance_period` — a period (at most 62 days; default this month): days worked, days and minutes late, days absent
  and off, hours; one person or a branch.
- `work_schedules` (the HR head) — everyone's schedule today (`own_hours` false: the default), since when it holds,
  changes of hours ahead (`changes`), days off, leave ahead, holidays, the accounts not on the staff list, and settings
  that could not be read.

So the owner asks the bot (the COO or the HR head) "Bugun kim kechikdi?", "Oktyabrda kim eng ko'p kechikdi?", "Aziz bu
oy necha soat ishladi?", and the answer comes from the records, with the numbers as computed. Only HR's agents have
these tools; others ask HR.

## Privacy: what is kept, and what never is

| Kept | Where, how long |
|---|---|
| each check-in and check-out: the Telegram account, the name from the staff list (or `people:`), the moment, the chat, the branch | `checkin_marks`, `keep_days` (730 by default), then deleted every night |
| for a mark made with a live location: **how far** from the branch's point and **how precise** the phone was, in whole metres (`distance_m`, `accuracy_m`) | the same row |
| which reminders and summaries went to whom, and when | `checkin_notices`, 7 days (it only stops a message going twice) |

**Never kept:** a latitude or longitude, a trail, a map — anywhere. A shared location is read in memory, compared with
the branches, and dropped: not in the marks (the first version's position columns are removed from the table), not in
the bot's journal of Telegram updates (the journal keeps a location message without its coordinates, and a live
location's updates are not journaled at all), not in a log, not in the audit. Outside the radius nothing at all is
recorded. The bot never tracks anyone: it reads a location only while a person shares it with the bot in their private
chat — for a few minutes, when they check in — and says when they can stop. No selfies, no phone numbers, never what
people write in the group.

- Where: the company's own PostgreSQL database on its own server. Nothing is sent anywhere else.
- Who sees it: the group sees its own day's report (names and times); HR's agents and, through them, the people who
  may ask HR (the owner included). The connector's answers carry names, branches and times only.
- Every command and press is in the audit (`package.command`: which command, which chat, the Telegram id and member
  name — not the text); switching the feature is audited (`people.group_feature`); a private message the bot could not
  deliver is audited (`tell_failed`: to whom and why, never the text).

## Limits

- Telegram cannot start a live location for anyone: the person shares it (📎 → Joylashuv → Jonli joylashuvni
  ulashish). The bot can only ask, and remind.
- A phone with a fake-location app can lie about where it is. Live location makes it harder than a one-time pin on a
  map, not impossible; where that matters, a device at the door (Verifix, Hikvision) is the answer.
- A waiting check-in (after ✅) lives in the running bot's memory: after a restart the person presses ✅ again.
- The bot can write first only to someone who has opened it (the Staff page's invite link does that). Someone who
  blocked the bot gets no reminders; the audit says so (`tell_failed`).
- Reminders go to the staff list's people (a role with Attendance, Telegram bound); the deprecated `staff:` list gets
  none.

## For developers

- `marketplace/packages/attendance-checkin/`: `package.yaml` (settings, the `attendance` feature), `provider.py` (the
  chat commands, the location handler, the every-minute reminders, the evening report, the nightly cleanup, the
  `report` / `unlisted` commands), `presence.py` (live location: sessions in memory, the distance rule, the replies,
  reminders and summaries; the texts in uz / ru / en), `book.py` (marks, schedules, the day and period computed; who is
  expected: `Book._registry`, the staff list's people holding a role with `attendance` through
  `EmployeeManager.holding`; the settings, `Settings.by_location`), `connectors/checkin/` (the attendance contract).
- Hours by day: `Settings.schedule(who, day)` takes the person's row of `employee_hours` in force that day
  (`Book._registry` reads each person's history through `EmployeeHoursManager.history`), the default's for what they
  do not set; `Settings.default_on(day)` is the default in force that day (`Book._defaults` records a changed `default`
  from today). The reminders, `_window`, the check-out reminder and the summary all go through `schedule(who, day)`.
- The tables (the package's own, made by `app.migrate`; 0.2.0 drops the 0.1.0 `lat`/`lon` columns in place; 0.3.0 adds
  `checkin_default_hours`: `valid_from` date primary key, `start_time`, `end_time`, `days_off` jsonb, `recorded_at`):
  `checkin_marks` (bigint identity id, `at` timestamptz, `day` the company's date, `kind` in | out, `telegram_user`,
  `person`, `display`, `chat`, `front`, `branch`, `source` button | command | agent | location, `distance_m` and
  `accuracy_m` together or not at all, 0–1000), indexes `checkin_marks_day_at` (a day or period) and
  `checkin_marks_user_at` (a person's last mark, the reminders); `checkin_notices` (telegram_user, day, what:
  `in60` / `in5` / `out` / `summary`, at; its primary key answers "was it sent?", `checkin_notices_day` the cleanup).
- The kernel hooks it uses are general: `@app.chat_command` (through `CompanyAPI.chat_command`), `@app.location`
  (through `CompanyAPI.location`: a location shared in a private chat, live updates included, only from someone who may
  use the bot and whose roles give the feature; the front never journals a position — `telegram._journaled` — and
  takes `edited_message` updates for live locations), `app.tell` (a private message to one person the company knows,
  through `CompanyAPI.person`/`may_use`/`has_feature`), `@app.schedule("* * * * *")` (every minute; a job that returns
  None says nothing in the log), `app.groups(feature)` / `app.post(…)`, `agentco.roles.with_feature`, and
  `bind(store, company_dir)` for a connector that comes with a package ([framework.md](framework.md)).
- Tests: `tests/test_attendance_checkin.py` (the board, schedules, the report, the contract),
  `tests/test_attendance_presence.py` (reminders, live location, the rule, privacy, language),
  `tests/test_roles.py` (who is expected, from the staff list).
