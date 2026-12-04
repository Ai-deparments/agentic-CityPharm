# Staff and branches

Many businesses keep their staff in an Excel file and a Telegram group. The platform keeps its own list instead: who
works here, at which branch, in which department and position, the **one Telegram account** bound to each person, and
the **roles** each holds — what they may do in the company's bots ([permissions.md](permissions.md#roles)). Check-in
reads who is expected at work from it ([attendance.md](attendance.md)).

Open it on the monitor: **Manage → Staff** (Uzbek: **Boshqaruv → Xodimlar**). Owners and admins see and change it;
someone else needs the permissions `staff.view` (see the list) and `staff.manage` (change it) — see
[web-access.md](web-access.md).

## Branches

(`company.yaml` here means the company's settings as one file: `branches:` are kept in `company.private.yaml` beside it, on the company's server only, never in git: [clients-and-privacy.md](clients-and-privacy.md).)

The **Branches** section at the bottom of the page lists where the company works: stores, offices, warehouses. Each has

| | |
|---|---|
| **Name** | "Chilonzor". Its id is made from it once (`chilonzor`) and never changes |
| **Address** | optional, as people write it |
| **Position** | where it is on the map: check-in with a live location checks against it ([attendance.md](attendance.md)) |
| **Radius** | how far from the position still counts as being there: 10–1000 metres, 50 by default — 20 m suits a small street shop, 40–60 m a shop in a mall (phones are often 10–40 m off indoors) |
| **Open (active)** | a closed branch is made inactive, not deleted: the staff list still names it |

The position is typed or pasted in one of these ways:

- the coordinates: `41.2995, 69.2401` (Google Maps: right-click the place → the numbers at the top of the menu);
- a **Google Maps** link from the browser's address bar (`…/@41.2995,69.2401,17z`, `?q=41.2995,69.2401`, a place's
  `…!3d41.2995!4d69.2401`);
- a **Yandex Maps** link (`?ll=69.2401,41.2995`, `?pt=…`, `whatshere[point]=…` — Yandex writes the longitude first; the
  page knows);
- `geo:41.2995,69.2401`.

A **short link** (`maps.app.goo.gl/…`, `yandex.uz/maps/-/…`) has no coordinates in it: open it in the browser and copy
the full address from the address bar. The platform never opens those sites itself.

The branches named during setup (company.yaml `company.locations`) are listed too, "from company.yaml", without a
position; editing one gives it an entry of its own under the same id. They stay in `company.locations` (the agents
that work per location are made from it), so they are made inactive rather than removed. Any other branch can be
removed while nobody on the staff list — working or not — names it.

In company.yaml (written by the page, under the same lock as `people:` and `groups:`):

```yaml
branches:
  - {id: chilonzor, name: Chilonzor, address: "Chilonzor 9-kvartal", lat: 41.2995, lon: 69.2401, radius_m: 50, active: true}
```

## Adding people

**Add a person**: full name, position, department (one of the company's installed departments), branch, phone, the day
they started, their own working hours (optional: from, to, days off — left empty, the company's hours apply; a "to"
before the "from", 22:00 to 06:00, is a night shift that ends the next morning and counts on the day it starts), the
**bot language** (O'zbekcha, Русский or English; left at "The company's", the company's language), and a note. A
9-digit phone number is taken as Uzbek (+998).

**Bot language** is what the bot writes to them in: its replies, the check-in reminders and messages
([attendance.md](attendance.md)). They can change it themselves with `/til` in the bot (it is saved on their record,
audited `staff.language`); someone who never chose gets replies in their Telegram app's language and the reminders in
the company's.

The same person twice is refused: the same name and phone, or the same name and branch. Two people with the same name
at different branches are fine.

**Mark as left**: they stay on the list with their last day; their Telegram account and any open invite link are let
go. **Working again** brings them back. Nobody is ever deleted from the list.

## Working hours

Check-in counts lateness from each person's working hours ([attendance.md](attendance.md)), so the hours keep their
history: **past days keep the hours they were worked under**. Someone who came at 09:30 last Monday on 09:00–17:00 stays
30 minutes late that day after their hours become 10:00–18:00 on Wednesday; from Wednesday on they are counted from
10:00.

**Edit** a person and change their hours; **Applies from** says from which day (today by default):

- **today** — from today on; the days before keep their hours;
- **a day ahead** (e.g. next Monday) — their current hours stay until then; the row shows **From 20.10: 10:00–18:00**
  and the dialog lists it under **Upcoming**, with **Cancel** to take it back before it begins;
- **a past day** — a correction, at most 62 days back. The dialog says it plainly: *lateness from that day is recounted
  with the new hours*. The days before it stay as they were.

The dialog also lists the person's **earlier hours** (from – until). A change holds until the next dated change, which
stays; a change back to what the day before had removes that day's change; saving the same hours changes nothing. A
night shift (22:00 to 06:00) is fine; the same start and end are refused. The hours of someone new are their first:
they cover every earlier day.

Every change of hours is audited as `staff.hours`: the person's id and name, the hours before and after, the day it
applies from (and until, when a later change follows), whether it recounts past days, and who made it — never anything
personal. A cancelled change ahead is audited too (`cancelled`).

**The HR agent can change hours too**, with an approval. HR writes "Aziz Karimovni 9–17 dan 10–18 ga o'tkaz" (any
wording); the HR head (or payroll, or onboarding) finds the person by name and asks for the change. Nothing changes yet:
the request stays in HR ([permissions.md](permissions.md#approvals)). If whoever asked approves for HR, it comes back to
them alone to confirm; otherwise HR's approvers (`approver_for: [hr]`, in `people:` or through a role) are told, each
privately, and the first press decides; the owner is not pinged (no HR approver at all: the owner, as before). It comes
with the change exactly as it will be made:

```
🟡 Tasdiq kerak #12 — Hamza:
Ish vaqti: Aziz Karimov (Chilonzor, Sotuvchi): 09:00–17:00 → 10:00–18:00, 15.10.2026 dan
```

**Approve** makes it, once: `✅ Bajarildi: Aziz Karimov ish vaqti 15.10.2026 dan: 10:00–18:00, dam: Ya.` The history
records it as made by `agent:hr.head approval #12`, and the audit has `staff.hours` and `approved_action`. A past day in
the request says that lateness from it is recounted. **A late approval never rewrites the past quietly**: a change asked
for from that day (or a later one) whose day has passed by the time it is approved is refused and changes nothing —
`⚠️ #12 bajarilmadi: bu so'rov 15.10.2026 kuni berilgan va o'zgarish 15.10.2026 dan boshlanishi kerak edi — bu kun o'tib
ketdi…` — so HR asks again with the date they mean. A correction asked for a past day on purpose (its preview said
lateness is recounted) still runs when approved.
Two people answering to the name ("Aziz") change nothing: the agent is told who they are (name, branch, position) and
asks which one. Only people working here can be changed, and only agents with the tool can ask (the HR head, payroll,
onboarding; not the analyst, the COO or the CEO).

## Importing from Excel

**Import from Excel** takes an `.xlsx` or `.csv` file (at most 10 MB and 5000 people):

1. The page reads it and guesses which column is which from the header — `F.I.Sh` / `ФИО` / `Full name`, `Telefon`,
   `Lavozim` / `Должность`, `Bo'lim` / `Отдел`, `Filial` / `Филиал` / `Do'kon`, `Ishga kirgan sana` / `Дата приема`. A title
   line above the header is skipped; another sheet or header row can be chosen.
2. Change any guess. The page shows what importing would do before anything is done: how many people are added, how
   many updated, how many are already up to date, which rows are skipped and why (no name, a "Jami" line, the same
   person twice in the file), what is left out of a row (a phone or a date that cannot be read, a department the company
   does not have), and the branches the file names that are not listed yet.
3. **Import**: new people are added; someone already on the list — the same name and phone, or the same name and branch
   — gets what the file says in the columns chosen; **nothing is deleted**. Branches the file names are added (without a
   position). It is all or nothing.

The file itself is read in memory and forgotten: it is never saved on the server.

## Binding a Telegram account

Each person can have exactly one Telegram account, and each account belongs to one person.

1. **Invite to Telegram** on their row makes a one-time link to the employees' bot — the onboarding bot (front
   `onboarding`, or the one the `hr-materials` package names) when the company has one, else the main bot
   (`groups.employees_front`): `https://t.me/<bot>?start=emp_…`. It works once, for 7 days, and is shown only then — copy it and send it to them.
2. They open it and press **Start**. The bot answers in their language: *"✅ Siz Demo Burger xodimi sifatida ro'yxatdan
   o'tdingiz: Aziz Karimov, Chilonzor."* Their language is their own choice (/til, the staff list), else the language
   they were hired in (the recruiter's candidate card, which then becomes their bot language), else their Telegram's
   when it is Uzbek or Russian, else the company's — never English by default (the owner, 2026-11-21).
3. The page shows **Telegram: Aziz (@aziz_k)** on their row.

The bot refuses — and changes nothing — when the link is unknown, already used or expired, when the person has left,
or when that Telegram account is already someone else's ("ask HR to unbind it"). **Unbind Telegram** lets an account go
(a lost phone, a new account); invite them again to bind another. A new link replaces an older one.

**Binding alone is not access to the agents**, with one exception. What a bound employee may do in the bots comes from
the roles they hold (below), or from an entry on **Bot users** (company.yaml `people:` and `can_ask`,
[permissions.md](permissions.md)); with neither, the bot treats them as a stranger. The exception (the owner,
2026-11-21): in the employees' bot — a Telegram front whose entry is the onboarding agent `hr.onboarding` — every active
employee bound to it reaches that agent, without a role, even with roles that reach no agent (check-in only): only that
agent, only in that bot, no package feature (`CompanyAPI.staff_agent`, `CompanyAPI.person_on`). The bot tells them so
when they bind. A company without such a bot keeps the rule above. The `/invite` links made in the bot are a separate thing and work as before.

## Roles

The person dialog (**Add a person**, **Edit**) has a **Roles** box: the roles the company made on **Manage → Roles**
(people who may manage people make them there; [permissions.md](permissions.md#roles)). Tick what the person is: "Xodim"
(the bot is only for check-in), "Rekruter" (the recruiter agent, and check-in), "Rahbar" (every agent and every
approval)… A person may hold several; they get all that the roles give. The roles take effect through their bound
Telegram account at once — no restart, no entry on Bot users needed — and stop the day they are marked as left. The row
shows each role as a chip. Giving roles needs `staff.manage`; each change is audited as `staff.roles` (the person's id
and name, the roles before and after). An import never gives roles.

## What the agents see

The HR agents (head, analyst, payroll, onboarding) and the COO and CEO read the list through the `staff` capability:
`list_employees` (by branch, department, working or left, a name or position) and `branches`. They get each person's
name, position, department, branch, start and end dates and status, their working hours today (`hours`; null = the
company's) and a change ahead (`hours_next`), whether their Telegram is bound and whether a phone is known — **never the
phone number or the Telegram account** — and how many people work in each branch and department. The HR head, payroll
and onboarding also have `set_work_hours` (above): a change, never made without a person's approval.

The system that answers is the platform's own `registry`, and it answers from this list (real data) unless company.yaml
asks for demo staff: it is the company's own data, so its `connector.yaml` says `default_mode: real`. A company that
chose demo staff (`connectors: staff: {use: registry, mode: mock}`; the page says so) switches back with

```bash
./bin/hrapp add registry --mode real      # = connectors: staff: {use: registry, mode: real}
./bin/hrapp restart
```

or **Connections → Staff list → real data**.

## What is kept, and what never is

| Kept | Why |
|---|---|
| full name, position, department, branch | who works where: what the business runs on |
| phone (optional) | to reach them; shown to HR on the page, never to an agent |
| start date, last day, working or left | the list's history; nobody is deleted |
| working hours (optional), with the day each began and who set it | check-in counts lateness from the hours of each day ([attendance.md](attendance.md)) |
| the bot's language (optional) | what the bot writes to them in |
| roles (their ids) | what they may do in the company's bots |
| the bound Telegram account (its id and name as Telegram showed it) | to know who checks in |
| an open invite's expiry, and only a SHA-256 of its link | the link itself is shown once and never stored |
| a short note | — but never any of the below |

**Never kept**: passport or ID card numbers, PINFL, birth dates, home addresses, salaries, photos. Personal data
cannot leak from where it is not stored. An import never reads such a column (its name gives it away: `Pasport`,
`JSHSHIR`, `Tug'ilgan sana`, `Manzil`, `Oylik`, `Зарплата` …; the page lists the columns it left out), and a note or a
position that looks like a passport or PINFL number is refused.

Every change on the page is recorded in the company's audit log with who made it and from where (`staff.*`): the
person's id and name, never a phone or a link. The bot records every binding and every refused link (`staff.bound`,
`staff.bind_refused`).

## For developers

- The list: `hrapp/apps/staff/` (`models.py`: the `employees` table and its rules; `managers.py`: every query on it —
  `holding(role ids)` is who the attendance package expects, `set_language` keeps a `/til` choice; migration `0001`
  also gives the admin role `staff.view` and `staff.manage`, `0002` adds `language`).
- Working hours: the `employee_hours` table (`EmployeeHours`: the person, `valid_from`, `start_time`, `end_time`,
  `days_off` — all NULL = the company's hours from that day — `changed_at`, `changed_by`; one row per person and day,
  `employee_hours_in_force`, whose index also finds the row in force on a day). The hours in force on a day are the row
  with the greatest `valid_from` ≤ that day: `EmployeeHoursManager.on(day, ids)` / `.history(ids)` and the pure helpers
  in `hrapp/apps/staff/hours.py`; `.set(…)` makes a dated change, `.cancel(…)` takes one back. A first row is dated
  `hours.SINCE_ALWAYS` = 2000-01-01: it covers every earlier day (before any mark the platform can hold, and a plain
  date — PostgreSQL's `-infinity` is not a Python date; the database refuses anything earlier). Migration `0003` made
  the table and copied each person's `employees.schedule` into such a first row; that column is read and written by
  nothing since and goes in a later release. The foreign key is NO ACTION: nobody with a history of hours is deleted.
- The agents' change: `set_work_hours` in the `staff` contract, `write: true, preview: true`; the `registry` connector
  finds the person through `hrapp/who.py` `find_people`, previews with `dry_run` (and pins "from today" to that day:
  the engine keeps a preview's `pinned` values in the call), and records `changed_by` from `hrapp/runtime/acting.py`
  (the agent and the approval the engine runs it under); `acting.asked_on()` (the company's day the approval was asked
  for, kept in its call as `asked`) is how it refuses a change whose day passed before it was approved.
- Roles: `hrapp/roles.py` (company.yaml `roles:`, a person's rights as the union: `effective`), read by
  `runtime/api.py` `CompanyAPI.person` for every message; the Roles page `apps/pages/services/roles.py`.
- Branches: `hrapp/branches.py` (company.yaml `branches:`, positions from maps links, the radius), `schema.Branch`, the
  plan's check (`resolver._check_branches`).
- The page: `hrapp/apps/pages/services/staff.py` (the work), `views/staff.py` (the API, audited),
  `frontend/src/pages/monitor/staff/` (the React view).
- Binding: `runtime/telegram.py` (`/start emp_…`) → `runtime/api.py` `CompanyAPI.register_employee` →
  `EmployeeManager.bind`.
- The agents: `marketplace/capabilities/staff.yaml` (the contract), `marketplace/connectors/registry/` (bound to the
  company's database like a package's connector).
- Tests: `tests/test_staff.py`, `frontend/src/pages/monitor/staff/*.test.ts(x)`.
