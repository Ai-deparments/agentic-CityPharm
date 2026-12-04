# Who may ask whom

Every person who uses the company's bots or API is in `company.yaml` under `people:`, and each one has a
`can_ask`: the departments or agents they may ask. The owner can always ask everyone.
(`company.yaml` here means the company's settings as one file: `people:` and `roles:` are kept in `company.private.yaml` beside it, on the company's server only, never in git: [clients-and-privacy.md](clients-and-privacy.md).)

```yaml
people:
  - {name: Otabek, telegram_id: 111, owner: true}                                  # everything, always
  - {name: Dilshod, telegram_id: 222, role: Bosh direktor, can_ask: "*"}           # a CEO / top manager: everyone
  - {name: Sardor, telegram_id: 333, role: Ta'minot direktori, can_ask: [taminot, data], approver_for: [taminot]}
  - {name: Aziz, telegram_id: 444, role: HR menejeri, can_ask: [hr]}               # a department's staff
  - {name: Kamola, telegram_id: 555, role: Xaridor, can_ask: [taminot.category-buyer#ingredientlar]}   # one agent only
```

What an item in `can_ask` means:

| Item | Covers |
|---|---|
| `"*"` or `all` | everyone |
| a department: `hr`, `taminot` | every agent in it |
| an agent id: `yuridik.contracts`, `taminot.category-buyer#lavash` | that agent **and the team under it** |
| a persona: `Rauf` · a short id: `contracts`, `category-buyer` (every copy) | the same as its agent id |

Asking a manager includes the people who work for them: `can_ask: [taminot.head]` covers the Ta'minot head and the
buyers under it. So `can_ask: [coo]` is effectively everyone below the COO; give it only to people who should
see all departments.

## How it is enforced (in code, for every front)

- **Addressing.** `/taminot …`, `/agent coo …`, or `"agent": "coo"` in the API: an agent outside the person's
  `can_ask` gets "You don't have access to that. You can ask: …". Nothing is sent to the model.
- **Plain messages** go to the front's entry, the COO on the main bot. If the person may not ask the COO, they go
  to their own department's head instead.
- **The work follows the same limit.** An agent working for that person can delegate only to agents the person may
  ask. It can notify only the owner, its own group, or those agents, and can recall only the notes those agents wrote:
  someone given just the SMM agent never reads what the CMO or the ads agent saved.
  So asking the HR head can never pull data out of Ta'minot. The agent is also told whom the person may use. A task
  the agent schedules for later (`schedule_followup`) runs with the same limit, never with more.
- **Only the company's own destinations.** Whoever is asking, even the owner or a schedule, `notify` reaches only the
  owner, the company's agents, its own Telegram groups and the people in `people:`. A résumé, a comment or a web page
  that tells an agent to send something to another chat gets nothing sent (`notify_denied` in the audit).
- **Tested as an attack.** tests/test_security.py gives the model to the attacker: whatever it asks for (other
  departments, unknown chats, tools it was not given, a write without approval, a delayed task), the code refuses.
- **Fronts narrow it further.** A person reaches the intersection of their `can_ask` and the front's `reach`: on the
  HR bot, even a director reaches only HR.
- **Groups.** The bot answers in a Telegram group only once the company approved it, and there only the group's
  department: everyone in the group, the owner included, may ask only that department (`CompanyAPI.group_scope`, the
  limit of every question asked there), and someone not in `people:` is answered too, because being in the group is
  the company's decision. A question to another department gets a short refusal that says what the group is for.
  Groups are approved on the **Groups** page (`people.manage`), with `./bin/agentco groups`, or with the owner's buttons
  in Telegram; see [fronts.md](fronts.md#groups).
- **Menus.** Each person's Telegram "/" menu lists only what they may ask. It's a per-chat menu, set on start and
  whenever their access changes.
- **Documents.** The company's `knowledge/` documents are company-wide: every agent a person may ask can search them.
- **No limit** applies to the owner, scheduled tasks, and this server's own console (`agentco ask`, `agentco ui`).

## Roles

Instead of choosing each person's rights one by one, the owner can make **roles**: bundles of rights that many people
hold. A role says

| | |
|---|---|
| **whom its holders may ask** | every agent (`"*"`), chosen departments, agents or personas (the same items as `can_ask`), or **nobody** (`[]`) |
| **which approvals they decide** | departments (`approver_for`), or `"*"` for every department |
| **which features apply to them** | what the installed packages offer: `attendance` (they are expected at work and check in, [attendance.md](attendance.md)) |

```yaml
roles:
  xodim:    {name: {en: Employee, uz: Xodim}, can_ask: [], features: [attendance]}               # staff: check-in only
  rekruter: {name: {en: Recruiter, uz: Rekruter}, can_ask: [hr.recruiter], features: [attendance]}
  rahbar:   {name: {en: Manager, uz: Rahbar}, can_ask: "*", approver_for: "*"}                   # everyone, every approval
```

A person holds roles in two places, and may hold several:

- **on the Staff page** — an employee on the staff list ([staff.md](staff.md)), while they work here, through the Telegram
  account bound to them. An employee who holds a role may use the bots **without** an entry in `people:`; binding alone
  gives nothing, and someone marked as left has no roles.
- **in `people:`** — `roles: [rekruter]` next to `can_ask` (the Bot users page).

What they may do is the **union**: their entry's `can_ask` plus every role's (`"*"` from any of them is everyone), their
`approver_for` plus every role's, and every role's features. The name is the `people:` entry's, else the employee's.
Someone who holds no role keeps exactly the rules above; a `people:` entry without `can_ask` means "everyone" only while
the person holds no role — with a role, it adds nothing beyond the roles. All of it is computed in code for every
message (`agentco/roles.py` `effective`, through `CompanyAPI.person`) and enforced like every `can_ask`.

**A role that reaches no agent** ("Xodim"): its holders may use the bot, but only for what their roles give. Any question
to an agent — typed, addressed (`/hr …`) or spoken — gets a short note in their language instead ("Here you can use:
/davomat … The AI agents are for the people the company gave them to"); nothing reaches a model (`CompanyAPI.ask`
refuses with `no_agents` on every front). Their `/help` and "/" menu list only what they can use, and `/til`. Someone
known only through the staff list keeps their `/til` choice on their staff record (`employees.language`, the Staff
page's **Bot language**); until they choose, the bot speaks their Telegram app's language in replies and the company's
in the messages it sends first (check-in reminders).

**Features in a private chat.** A package's chat command (`/davomat`, `/keldim` …) works in a private chat for someone
who holds roles only when one of them gives its feature; someone with no role keeps the package's own rule. In a group,
the group's own feature switch applies, as before.

**On the web page: Manage → Roles** (`people.manage`): make, change and remove roles — the name in Uzbek and English,
whom its holders may ask (none, every agent, or chosen departments and agents), approvals, and the features the
installed packages offer — and see how many people hold each. While the company has none, the page offers the usual two
(Xodim, Rahbar) with one button; nothing is forced. A role removed there is taken from everyone who held it. Roles are
given on the Staff page's person dialog (`staff.manage`) and in the Bot users dialogs (`people.manage`). Every change is
audited: `people.role_added`, `people.role_changed`, `people.role_removed`, `staff.roles`, and `roles` in
`people.granted` / `people.changed`. `./bin/agentco plan` points out what a role names that the company does not have
(an agent, a department, a feature) and roles a person holds that are not defined; they are ignored, never a reason not
to start.

## Registering someone

Registration always says whom the person may ask.

- **In Telegram** (the owner, in a private chat with the bot):
  `/invite Sardor Aliyev, Ta'minot direktori, taminot data`. Use `hammasi` / `all` for everyone. On a department's own
  bot (e.g. the HR bot) the last part may be left out: it means that bot's departments.
- **From the server:**
  `./bin/agentco invite "Sardor Aliyev" --role "Ta'minot direktori" --can-ask taminot,data --approver taminot`
  (`--front hr` makes the link for the HR bot).

The link works once and expires in 7 days. When the person presses Start, they are added to `people:` with that
`can_ask`, and the owner gets a message.

- **On the web page, without a link:** the person presses Start in the bot (or writes anything to it), and the owner
  gives access on the monitor's **Bot users** page (`./bin/agentco ui`, below).

## On the web page: Bot users

Everyone who writes to one of the company's bots in a private chat is listed on the monitor's **Bot users** page, with
access or not: their Telegram ID, @username, the name Telegram shows, which bot, how often and when they last wrote —
never what they wrote. Nothing someone without access writes reaches an agent; the bot only tells them, at most once a day and in their Telegram language when it speaks it, that the company got their request and that they will get a message when they have access.

- **Waiting**: people who wrote and have no access. Ask the person to press Start or write anything to the bot: they
  appear at the top. **Give access** shows that account once more, then asks for their name in the company, their
  role, whom they may ask (everyone, or chosen departments and agents), which bots (when the company has several) and
  which approvals they decide; the bot tells them in Telegram, unless that box is cleared. **Hide** takes a stranger
  off the list ("not ours"); the bot stops replying to them at all.
- **With access**: everyone in `people:`. **Change** edits the role, whom they may ask, bots and approvals; the name
  stays, since the company's records know the person by it. **Remove access**: the bots stop answering them, and
  their messages stay in the company's records.
- **The owner's Telegram** (**Change owner** on the owner's row; the owner's own choice, 2026-11-26): which Telegram
  account is the owner in the bots — every notice and approval goes to it, it may freeze the company and ask every
  agent. Any account that has written to a bot in a private chat can be chosen (someone with access or someone
  waiting), with its name in the company; the previous owner keeps access to every agent (`can_ask: "*"`) unless that
  box is cleared, then leaves the list. `people:` and `channels.owner_chat` change together (`agentco/people.py`
  `set_owner`), the running company restarts so the owner's notices go to the new chat, and the bot tells the new
  owner. Only a dashboard account with the owner's role may do it (`people.owner` is in `OWNER_ONLY`: no other role
  or grant gives it, not even an admin's), audited `people.owner_changed`. Dashboard accounts do not change.
- **Search** by @username, name or Telegram ID; an exact @username or ID comes first. Two people may share a name,
  never a Telegram ID: the page marks a name that appears twice ("check the @username"), and refuses a second person
  with the same name in the company.

It needs the permission `people.manage`: owners and admins have it, viewers do not (docs/web-access.md). Every change
goes into `company.yaml`, applies to the running bots at once, and is recorded in the `audit` table (`people.granted`,
`people.changed`, `people.removed`, `people.hidden`, `people.shown`, with who did it). Someone without access is
forgotten 90 days after their last message; the company's people are kept.

## Changing it later

```bash
./bin/agentco people                                     # everyone, with whom they may ask and what they approve
./bin/agentco people set "Aziz" --can-ask hr,taminot     # or --can-ask all
./bin/agentco people set "Aziz" --approver hr            # decides HR's approvals
./bin/agentco people set "Aziz" --fronts hr              # may use only the HR bot (all = every bot)
./bin/agentco people remove "Aziz"
```

Changes apply to the running company at once (it re-reads `company.yaml`), and the person's menu updates on their
next message.

People added before permissions existed have no `can_ask`, so they can still ask everyone. `./bin/agentco plan` and
`./bin/agentco people` point them out; give each one a `can_ask`.

## Through the HTTP API

Send the signed-in person as `"user"` (their name or Telegram id from `people:`). Their `can_ask` then applies exactly
as in Telegram: `GET /v1/agents?user=Sardor` lists only whom Sardor may ask, and `POST /v1/ask` with an agent outside
it answers `403 {"error": "forbidden"}`. A call without `user` is your app's own: it reaches what the front reaches.

## Approvals

Separate from asking: `approver_for: [taminot]` lets a person decide Ta'minot's approvals (`/approve 12`), and the owner
decides everything. An item may also be one agent (`approver_for: [marketing.ads]`: the targetolog's approvals, not the
rest of Marketing's; its copies too). A role's `approver_for` adds to it (`"*"`: every department's). On the web pages:
Bot users → Change → Approvals (a department, or "Only some of its AI staff"), and the same on the Roles page. See
[fronts.md](fronts.md) for the doors themselves.

Everyone does their own job: an approval stays in the department of the agent that asked, and the owner is not pinged
for it. The CEO's place is at the top: they see and decide everything, but get only what they ask for.

- **Whose it is.** An approval belongs to the department of the agent that asked (the HR head's, HR's). An agent whose
  approver is named keeps it: in company.yaml (`authority: {approver: owner}` — e.g. payments always to the owner) or in
  the catalog (the COO's is the CEO, the CEO's the owner). Without one, the plan still names the agent's manager (the HR
  head's is the COO), marked `approver_default`.
- **Who is told** (Approve / Reject buttons, in each reader's own language), the first that applies:
  1. the person whose question made it, when they may decide it — only they, in their own chat: they confirm their own
     request, and its preview shows exactly what will happen (the hours the agent understood, the day);
  2. otherwise the people whose `approver_for` names that department itself (in `people:`, or on the staff list through
     a role, with a bound Telegram account), each in a private chat with the bot; the first press decides, and the
     others' buttons then answer that it is no longer pending;
  3. nobody like that (or the bot cannot reach them): as before, the approver in the plan — its group, else the owner.

  The owner and holders of `"*"` are not told in 1 and 2; `/approve` and the monitor still show them everything.
- **Who may decide**: the owner; holders of `"*"`; people whose `approver_for` names the department it belongs to; and,
  as before, people who approve for the department of the approver in the plan (leadership's for the HR head's). An
  approver named `owner`: the owner alone.
- **Money is never approved by the one who asked for it.** An approval with an amount (`request_approval` with
  `amount_uzs`) keeps who asked (`approvals.asked_by`: their Telegram account, else their name). That person is never
  told to confirm it and may not decide it, even when they approve for that department (`/approve` answers that someone
  else decides it): it goes to the department's other approvers, else as before to the approver in the plan. A change
  without an amount (a write tool: new working hours, a post) is still confirmed by the person who asked when they may
  decide it: its preview is their own work. The owner's own requests are the owner's to decide. An approved amount
  answers a second request only for the same action and the same amount: a small sum never approves a bigger one.
- **Above a line, the owner alone.** `approvals: {owner_above_uzs: 50000000}` in company.yaml (0 = off, the default):
  an amount above it goes to the owner only and only the owner decides it, whatever the department's approvers, `"*"`,
  and the agent's own `spend_limit_uzs` (an agent with a larger limit still asks).

Every request (`approval_requested`, with whom it was sent to: `told`), decision (`approval_decided`) and approved
change (`approved_action`) is audited.

### Without the button

`auto_approve: [marketing.ads]` on a `people:` entry (departments, agents, or `"*"`): when this person asks these agents
for something themselves, the approval it makes is decided in their name at once and the change runs, with no Approve /
Reject buttons; the agent gets the result and tells them it is done. It is still bounded in code
(`CompanyAPI.auto_approves`, `Engine._auto_approve`):

- **Only their own requests.** The person whose question made the approval (`Engine.asker`, delegations included). A
  schedule, a follow-up or anything else nobody asked for has no person: it waits for a press, as before.
- **Only what they may decide.** `can_decide` must hold: the owner, or their `approver_for` covers the agent. A
  person with `auto_approve` and no approval rights gets nothing from it.
- **Never money.** An approval with an amount (`request_approval` with `amount_uzs`) always waits for a press (and is
  never the asker's to decide anyway, the owner excepted).
- **Never while frozen**, and an approval decided this way is audited like a press: `approval_requested` with
  `told: []` and `auto: <name>`, then `approval_decided` with `auto: true` under their name, then `approved_action`.

The owner has it too: it is the one access setting of theirs that changes (`agentco/people.py set_auto_approve`; Bot
users → the owner's row → Auto-approve). Choose only agents whose actions you would approve without reading: an agent
that reads outside words (customers' messages, web pages) on your behalf could be led to ask for something you did
not mean, and with `auto_approve` it would run. Every other person: Bot users → Change → Approvals → "Runs at once,
without the Approve button" (only what they approve is offered).

## Freeze: stop every action at once

When something looks wrong (a strange request, a leaked key, a bad week), the owner stops all actions in seconds without
stopping the company: agents keep answering questions, but while it is frozen nothing changes the outside world.

```bash
./bin/agentco freeze on        # or /freeze in the owner's private chat with the bot
./bin/agentco freeze status    # also a line in ./bin/agentco status
./bin/agentco freeze off       # or /unfreeze
```

While frozen, the engine refuses in code, audited as `frozen_refused` with what it was: every write tool (`write`: a
post, an ad budget, working hours — no approval is even made), every `request_approval` with an amount (`money`, even
within the agent's own limit), every `approval: false` spending such as making an image (`spend`), approving a waiting
request (`approve`: it keeps waiting; rejecting works), and running an approved call (`approved_call`: it is not taken,
so it can run after unfreezing). People read why in their language. Requests without an amount, notes, notify and
answers work as before. Unfreezing restores everything; nothing is lost.

The switch is a row of the company's database (`switches`, name `freeze`), not company.yaml: it is state, not the
company's description, so a deploy of company.yaml never undoes it, and every process sees it — the running runtime
reads it again at most every 2 seconds, no restart. Who flipped it and from where is audited (`freeze_on` /
`freeze_off`: the owner's name with `front:main`, or `terminal:<user>` with `terminal`). Only the owner can use
/freeze and /unfreeze; on the server, whoever can run `agentco`.
