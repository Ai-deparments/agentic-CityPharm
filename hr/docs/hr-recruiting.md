# HR recruiting: the candidate bot, the reserve and outbound sourcing

The recruiting line of the HR module (`hrapp/apps/hr/recruitment/yollash/`, models in
`hrapp/apps/hr/recruitment/yollash_models.py`, migration `hr.0005_yollash`). Why it is built this way, and what the
recruiter agent may read: [decisions/018](decisions/018-hr-agents-v2.md). The pages are in `frontend-hr`
(`/hr/recruitment/inbound`, `/reserve`, `/outreach`, the candidate card, and Settings → "Bot va manbalar").

The code is the source of truth: where this page and the code disagree, believe the code.

## The candidate bot (inbound)

A **separate bot** with its own token, `HR_CANDIDATE_BOT_TOKEN`. It is the only Telegram bot of the company that talks
to strangers; the staff bots stay closed to them exactly as before (`runtime/telegram.py`, unchanged;
`tests/hr/test_yollash_staff_bot.py`). The runtime refuses to start it when its token is also a staff bot's token.

**Or on the staff bot itself** (the owner's decision, 2026-11-18): a Telegram front with `candidates: true` in
company.yaml `fronts:` (the main bot is `fronts: main:`) hands a stranger's private messages and button presses to
the same interview code (`yollash/runner.shared_bot`, `TelegramGateway._for_candidates`). A stranger is someone in
neither `people:` nor bound on the staff list; the company's people, a Staff page link (`/start emp_…`), an invite and
groups stay the front's as before. The strangers' updates never enter the front's journal (so `/stop` still deletes
everything they left) and never reach `CompanyAPI` or an agent. The front keeps the one `getUpdates` of its token; the
interview's upkeep (decisions delivered, answers graded again) runs on its own thread. The plan refuses `candidates`
on an API front or without the HR department. `tests/hr/test_yollash_shared_bot.py`.

It never goes through `CompanyAPI` and never reaches an agent's tool loop: its only model calls are one-shot, tool-less
calls in the recruiter's name (`interview.Model`), recorded in `usage` as `hr.recruiter:bot`, and capped at a quarter of
the company's daily budget (`interview.BOT_BUDGET_SHARE`): strangers can never use up what the agents need.

**How it talks** (the owner's words, 2026-11-18: "he should answer like a person, not like a bot, and don't make many
buttons"). Like the company's HR people would write: short, on «siz» / «вы», no capitals or office language
(`yollash/texts.py`). It introduces itself as the company's HR ("<Kompaniya> HR" / "HR <Компания>", with the company's own name) and never
calls itself an AI, a bot or an assistant — not in the greeting, the consent or the replies (the owner's decision,
2026-11-19); it never claims to be a person either, and never makes up an employee's name. Asked «are you a bot?» it
answers in one light line that it is the company's HR writing about the vacancy; asked again (`dialog.HONEST_AFTER`),
one short honest line (the HR department's program writes, people at HR decide). `agents/style.not_for_people` holds
it in code: no form phrase («ответ записан», «HR посмотрит», «теперь 5 вопросов»), no «AI / bot» unless the person
insisted, no «I am a human», no private words — a model reply that has one is replaced by the fixed text, and
`CandidateBot.send` refuses private words and «I am a human» whoever wrote them.

**A conversation, not a form** (the owner, 2026-11-19, after a live chat). The interview's questions are topics; each
message goes to the talking model with the topics (done / now / open), the follow-ups still allowed and the dialog.
It reacts to what was said (a voice message as its words), asks ONE follow-up when an answer is short or opens
something («2 yil Korzinkada» → «kim boʻlib?»), at most `dialog.MAX_DEEP` on a topic and `MAX_DEEP_ALL` in all (code),
says which topics a message answered (one message may close several: they are saved when their turn comes, never
asked) with points 0–10 and a reason (`InterviewAnswer.max_points` = 10; without them the grader's 0–4 as before),
and words the next topic itself. «All the questions at once» sends them as one list (asked before the interview: the
list comes right after the phone). Who writes, a question, «повторите», «на русском», «wait» move nothing. The code
saves, scores and decides; the model only reads and words. A person quiet mid-way (the bot spoke last, a step open)
gets one soft reminder 3 h after the bot's last message and a second a day later, then nothing; never in the quiet
hours (limits.in_quiet), only from the door the chat talks through (`bot.remind_due`, from the runner's loops, the
bubbles on a thread of their own). A person from the reserve is offered what fits their profile (headline and skills
against the vacancy titles, `vacancies.fitting`); when nothing fits, they are told so honestly, kept in the reserve,
and hear the other openings only if they ask. `tests/hr/test_yollash_suhbat.py`.

**It talks like an agent, the code keeps the flow** (the owner's words, 2026-11-18: "it should think, type, do what
it is asked and answer what the person said, not push its own"). While it works it shows "typing…"
(`bot.Typing`: `sendChatAction` at once, again every 4 s until the reply goes). Every free text, at every step, goes
to a talking model (`yollash/dialog.py`, tier T1, the bot's own usage line and budget share) with the last 12 turns,
the step and what it still needs, the vacancy texts and the company's materials; it writes one short reply in the
person's language that first reacts to what they said (answers from the given facts, switches language, repeats,
explains the job, waits) and then the bot asks its step again. It never states a fact it was not given (salary,
address, hours…): it says the question goes to HR, recorded as `bot.question_for_hr` and shown on the card's dialog.
Code decides everything that moves: consent, the job, the name, the phone, an answer saved and graded; the model only
gives a reading (`intent`, `job`, `language`) that the code checks, and a consent "yes" is never taken from it. Code
reads first without the model: "давайте на русском" / "oʻzbek tilida" (`understand.wants_language`), "повторите
вопрос" (`wants_repeat`), the name (`understand.name`), a phone inside a sentence, bare yes/no/number
(`understand.bare`). The name and phone never reach the model, nor does a message that tries to steer it. A reply is
used only if `dialog.checked` passes it (no link or contact, no number that is not in its context, no decision, no
"I am a person", no protected topic, the right language); otherwise, and when the model fails or the budget is spent,
the fixed text goes (`texts.py`): never silence. The dialog is kept in `hr_bot_chat.data["talk"]` (30 turns, 500
characters each, company clock), before the consent only in memory; `records.purge_expired` drops it with the chat.

- **One language, no buttons for it.** Telegram's `language_code` (`ru…` → Russian, anything else or none → Uzbek);
  the person's first text decides when it is clearly Russian (Cyrillic without ў қ ғ ҳ) or clearly Uzbek (Cyrillic
  with them; Latin with oʻ/gʻ or words like ha, xoʻp, mayli, yoʻq) — then the consent is shown again in that language
  (except a "yes" in Uzbek to a Russian consent from someone whose Telegram is in Russian: they read it, the chat goes
  on in Uzbek). After the "yes" the language is the chat's (`hr_bot_chat.language`). `/stop`, `/help` and the "slower
  please" answer are in that one language too.
- **Free text, read by code** (`yollash/understand.py`, never a model): a yes ("ha", "xoʻp", "mayli", "roziman", "ok",
  "👍", "да", "давайте", "согласна", "не против"; a text that begins with one and has no "no" in it), a no (outreach's
  own list — "yoʻq", "kerak emas", "нет, спасибо" — plus "не согласен", "rozi emasman", "hech biri"), a vacancy by its
  number or a part of its name, in any case. Anything unclear is asked again in one short line.
- **Buttons:** only Telegram's "share my number" (`request_contact`) at the phone step. The old version's buttons
  (`c:ok:uz`, `c:ok:ru`, `c:no`, `m:apply`, `j:<id>`) still work in chats that kept them; pressed mid-interview they
  lead back to the open question.

1. `/start` (any payload — a staff `emp_…` link binds nobody here) or any first message → one short consent in one
   language: what is kept (name, phone, answers), who sees it (HR only, only for hiring), how long after a refusal (the retention days, `limits.retention_days()`),
   `/stop` deletes at once — ending "Davom etamizmi?" / "Продолжим?". The person answers in words. **Before the "yes"
   nothing is written to the database**: the language the consent was shown in lives only in the bot's memory
   (`CandidateBot._pending`, bounded, a day at most; after a restart the consent is simply shown again). **"Yoʻq /
   Нет" stores nothing.**
2. Right after the "yes", the vacancies the person has not applied to yet (no "what shall we do?" step): one →
   "Hozir bizda ochiq oʻrin: X. Shunga topshirasizmi?" (yes / no); several → a numbered list in one message, answered
   with a number or a part of the name (kept on the chat as `data.offer`, state `ASK_JOB`); none → "Afsuski, hozircha
   ochiq oʻrin yoʻq…". Then "Tanishib olaylik — ismingiz va familiyangiz?" → phone (the contact button, only the
   person's own number, or typed).
3. The interview (a conversation since 2026-11-19, see above; no count of questions any more): "Rahmat, {name}! Endi
   tajribangiz haqida gaplashsak…",
   then each question as plain text (no "Savol 1/5"), after each answer a short "got it" in turn from a fixed set
   (`texts.ACKS`: "Tushunarli.", "Rahmat.", "Yaxshi, keyingisi:", "Yozib oldik."), and "Va oxirgi savol:" before the
   last; at the end "Rahmat, suhbat tugadi! Javoblaringizni HR koʻrib chiqadi va shu yerda xabar beramiz." Questions
   come from the recruiter's materials (the script's own questions; else drafted by the model from the vacancy,
   requirements and skills; else four fixed ones). Answers by text or voice (voice through the company's `speech`
   connector, at most 3 minutes; without it the person is asked to type). `/start` mid-way repeats the step the
   person is on. `tests/hr/test_yollash_human.py`.
4. Each answer is graded 0–4 by the model against its criterion; **the code** clamps the points, computes the total
   out of 100 (Σ points × weight / Σ 4 × weight) and maps it to the Rating scale. The rating is a hint on the card.
5. The card goes to HR: `/hr/recruitment/inbound` and the candidate card (answers, points, the grader's reasons, a
   flag when an answer tried to steer the grader).
6. **A person decides** with the Hire / Reject button (`POST /api/hr/recruitment/cards/<id>/decide`,
   `hr.recruitment.edit`, audited). No model output and no agent tool leads there. On hire the candidate moves to
   HIRED, gets an HR record (staff list row + HR profile in ONBOARDING, legacy id `cand-<id>`) and onboarding is
   started (`onboarding.start_for_new_hire("cand-<id>", job_title)`: a lesson of the job title's onboarding materials);
   on reject the reason is kept and the data is deleted after the retention days. The bot tells the person in their
   language (an https onboarding link only if the onboarding side answers one; the materials line's lessons come in
   the staff bot instead). Moving the candidate to Hired or Rejected on the
   pipeline board is the same decision (`services.transition` → `cards.on_stage`); moving a rejected one back into the
   pipeline makes them undecided again.
7. `/stop` at any time deletes the chat and every undecided or rejected application from the bot (never a hire), and
   the company account never writes to that person.

The person's words are untrusted: before the model sees an answer, contacts and the person's own name are removed and
the text is framed between `<answer>` tags it cannot close (`privacy.frame`); the grader is told never to follow it, and
the code flags steering on its own (`privacy.looks_like_instructions`). What the talking model wrote reaches the
candidate only after `dialog.checked`, else the fixed text goes. Private chats only; a flood guard per person (12 a minute, 120 a day, 3
applications a day, a /stop does not reset it) and for new people (60 an hour, each person counted once). A voice
message over 3 minutes or 2 MB is refused (the duration the app reports is only a claim).

A person's age and sex are never a filter or a reason (Labour Code of Uzbekistan): the `age` material never reaches the model,
lines about age, sex, family, religion, nationality or health are taken out of the vacancy, requirements and company
text before the model sees them, a script's or the model's question about them is never asked (`privacy.PROTECTED`),
the card shows age only as information, and the reserve has no age filter.

## The reserve (outbound only)

Only outbound candidates are in the reserve: a `Candidate` with **no vacancy** (`job` NULL), source tag `outbound`, tag
`rezerv`, and a card (`CandidateCard`: origin TELEGRAM or HH, headline, skills, city, the public link). Inbound
candidates come from vacancies (the bot) and go to the vacancy's pipeline. The existing recruitment pages and
endpoints never list the reserve. HR puts a reserve card on a vacancy with "Vakansiyaga qo'shish" (`assign`): it leaves
the reserve and joins that pipeline at Applied. A reserve card nobody put on a vacancy is deleted after 180 days
(`limits.RESERVE_DAYS`), and at once when the person says "no" (only the keyed hashes stay; a later post of theirs
is not kept again).

### Searching the reserve and the candidates (2026-11-27)

Every search of people (HR's agent `hr_find_candidates` and `hr_search`, the Rezerv page's search box) reads one
index over EVERY candidate, never a page of the newest (the incident: «rezervda dasturchi bormi?» was answered from
the newest 20 cards of 87, the programmers were the two oldest).

- **Chunks** (`recruitment/search_models.py`, migration `hr.0022_candidate_search_index`): each candidate's searchable
  text — name and @username, wanted position, the vacancy they are on, skills, city, resume and cover letter, an
  attached CV's text, HR's comments and evaluation notes, interview answers (not the questions), their own messages to
  the recruiter — cleaned by `privacy.without_protected_facts` and cut into `hr_candidate_chunk` rows (kind, passage,
  `search_text` in one spelling, `search_vector` stored by PostgreSQL, GIN `hr_candidate_chunk_fts`). A person's age and sex are
  never indexed; the radar's own words (`CandidateCard.vacancy`, `match_reason`) are not either.
- **Always current** (`recruitment/candidate_index.py`): a save or delete of any model that feeds it, and the bulk
  `update`/`bulk_create`/`bulk_update` of their querysets (`IndexedQuerySet`), mark the candidate; the chunks are
  rebuilt when the transaction commits, and a search first rebuilds what is still marked and anyone never chunked.
  A rebuild whose sources hash the same (`hr_candidate_search_state.digest`) writes nothing. The runtime's
  `hr-search-index` thread (`runner.index_loop`) checks every candidate by digest at the start and once a company day,
  and every 2 minutes rebuilds those changed since their chunks were built; `./manage.py hr_search_index [--full|--status]`
  does the same by hand. The migration fills nothing itself: the first beat (or the first search) does.
- **The query** (`recruitment/candidate_search.py`, `recruitment/roles.py`): words in any script and one spelling
  (Uzbek Latin/Cyrillic, Russian, English), endings dropped (dasturchilar, программистов); a word naming a kind of work
  is looked for as all its words (`roles.ROLES`, edited by hand: dasturchi = программист = developer = Python…), a narrow
  one (`roles.NARROW`: react, figma) only as itself. Every word must match; a role word in the wanted position or the
  vacancy ranks first, elsewhere only (a resume that mentions it) is `also_mentioned`; nobody matching every word →
  the best partial matches, marked `partial`. One SQL ranks the whole pool: `total` = every match, the page from
  `offset`, the best passage as `why`.

A vacancy post — another company's advert («Tashkilot:», «Talablar:», «Biz taklif qilamiz», «Требуется», «E'lon
muddati tugagan», #vakansiya) — is never a lead, whatever the model says (`understand.employer_ad`, checked first in
`outreach.read_post`). A vacancy title's note in brackets and words like test/sinov/yangi never match
(`vacancies.profile`), and a title's word matches only as a whole word with an Uzbek or Russian ending, or as another
word of the same kind of work (`vacancies._hits`).

## Outbound sourcing

**The reserve is searched on hh.uz; Telegram only behind HR's switch** (the owner, 2026-11-30: Telegram groups gave
junk cards — «Nomzod», emoji, ads — that reached 1C). `RecruitingSettings.tg_search_on`, off by default and after
migration hr 0025 for every company: off, `discover.discover_tick` searches no chat and `outreach.telegram_tick` joins
and reads no group and makes no card (each checks it itself, so every road stops); hh searches run either way. People
who write to the recruiter first, the replies, and the messages to people found before go on. HR switches it on the
Bot va manbalar settings (API `bot/settings` `tgSearchOn`, with `tgSearchChangedBy` / `tgSearchChangedAt`; the log
says `sourcing.tg_on` / `tg_off`, the audit `hr.recruitment.settings_saved`). A reserve card still never goes to 1C
(hr-1c-sync `skip_reserve`).

**The company's own open vacancies drive it** (the owner, 2026-11-19: «по нашим вакансиям, а не рандом»;
`yollash/vacancies.py`). Only ACTIVE jobs count. None open → no source is read, no hh search runs, no group is
discovered, nothing is drafted; the runtime log and the recruiting log say so once (`sourcing.paused` / `resumed`),
and the Rezerv page shows it. hh searches one query per open vacancy (title + the office's city, once an hour each)
besides HR's own searches; the discovery asks Telegram only with words made from the vacancies and keeps a group only
when its title names one of their professions or cities (`RecruitingSettings.auto_join_found`: on = found groups start
enabled and are joined, as before; off = they wait for HR). A post or resume becomes a lead only when it fits ONE open
vacancy: the model names it (`vacancy_id`, checked against the open ids by code) or, without the model, the code
matches the title's words (Latin and Cyrillic alike, a known other city rules it out). The card keeps the vacancy and
why (`CandidateCard.vacancy`, `match_reason`; still a reserve card — `job` stays empty, it is not an application); a
lead that fits nothing is dropped. The first message names that vacancy (role, place, schedule and salary only when the
vacancy gives them). A vacancy closed later: its waiting messages are BLOCKED ("vacancy closed") and never sent.
Messages drafted before this rule (no vacancy on the card): `outreach.rematch_waiting()` counts which fit (dry run);
`apply=True` puts the fitting ones on their vacancy with a new draft and cancels the rest — only on a person's decision.
The home page's "applicants" count people who applied, not the reserve.

Sources are HR's list (Settings → "Bot va manbalar"): public Telegram channels and groups, hh.uz resume searches
(`<text>; <city>`), and OTHER — kept as a note, never run. **"cloz"** from the owner's words is unknown: add it as
OTHER with a note until someone says what it is.

- **Telegram** (the company's own user account, Telethon/MTProto): joins a public channel or group it was given (never
  a private invite link: refused when added and when run), reads new posts, and a post becomes a lead only when the
  code sees a job-seeker post (`#rezyume`, "ish qidiryapman", "ищу работу" …); the model then reads it with the
  contacts and the author's name removed and says the role, skills and city (never the post's own words as a
  headline). Contacts are taken from the post by code: the author's; a channel post without an author gives the first
  @mention, which always waits for HR, even in AUTO. One card per post and per person.
- **hh.uz** through the `jobs` capability (`hh` connector, official API, the employer signed in on the HR page Settings → hh.uz — `/oauth/hh/callback`, hrapp/hh/web.py — or with `hrapp hh login`). Resume search needs the
  employer's **paid** access: without it nothing is made and the log says so with hh's own link to open by hand. Demo
  rows never become people.

## Writing first messages (the company Telegram account)

A message is composed from the **company-info materials** (the model sees the person's public headline and skills,
never a name or a contact; without materials a fixed polite text) and always ends with the opt-out line
("Qiziq bo'lmasa, «yo'q» deb javob bering — boshqa yozmaymiz."). The outreach queue
(`/hr/recruitment/outreach`):

- **APPROVE** (the default): drafts wait for HR's "Tasdiqlash" button (one or a batch). **AUTO**: approved at once,
  but only for a post's own author whom the model read as a job seeker; switching AUTO off returns what it approved
  by itself to the drafts. Either way the hard limits below still apply.
- Hard limits in code (`limits.py`): at most **10 an hour** and **30 a company day** whatever the settings say (the
  settings may only lower them; defaults 5 and 20; a failed try counts), **90 seconds** between two sends, half an
  hour of pause after a failed send (a flood wait), never in the **quiet hours** (default 21:00–09:00 on the
  company's clock; any length, or switched off by HR: `quiet_on`) and never at night (22:00–08:00; HR may switch it
  off: `hard_night_on`, on by default), nothing while the company's timezone is unknown, one message per beat
  (every 5 minutes).
- **«Hozir yubor / Отправить сейчас»** (the owner, 2026-11-27: «если человек сказал пиши — он несмотря на время
  напишет»): a person's button on a draft or an approved message (the queue, the candidate card), `manage.py hr_hozir
  <id>` on the server, or the HR agent's `write_to_candidate` for someone who may decide. That message is not held by
  the quiet hours or the night and goes within about 30 seconds; the caps, the gap, the pause after a failure, the
  timezone, a "no", one first message per person and a closed vacancy hold it as any other. Who asked and when:
  `hozir_by`, `hozir_at` on the message and the journal's `outreach.hozir`.
- **One first message per person, ever**: keyed hashes of the person's username AND Telegram id (both kept, a secret
  of their own in the database, not SECRET_KEY), and a database unique rule: a message is marked SENDING and committed
  before it is handed to Telegram, so a crash never sends it twice.
- **"No" stops everything for that person for good**: a reply like "yo'q", "kerakmas", "нет", "не интересует",
  "не пишите", "stop" (NFKC, every apostrophe and Uzbek Cyrillic variant) cancels what waits and blocks new drafts for
  the PERSON — every contact row of theirs (`OutreachContact.person`), the @username checked against the id before a
  send; HR can mark it by hand, and /stop in the candidate bot does the same. Messages from people the company never
  wrote to are ignored and not kept.
- **A send whose outcome is unknown** (a timeout after Telegram may have taken it) is UNKNOWN, not FAILED: the person
  counts as written to, and only HR's "Yetkazildi / Yetkazilmadi" on the queue's "Nomaʼlum" tab settles it.
- Everything is logged (`hr_recruiting_event`: drafted, approved, sent, failed, blocked, declined, sources joined and
  failed, hh without access …) with ids only.
- **The account interviews the person itself** (the owner's words, 2026-11-18: «он должен проводить опрос и довести его
  до онбоардинг бота»; `yollash/recruiter.py`): a reply that is not a "no" goes on, in that private chat, into the
  candidate bot's own steps — the consent in words, the vacancy, the name, the phone (typed: an account has no button),
  the questions, the grades — through `AccountRecruiter`, which IS `CandidateBot` on the account (`AccountTransport`).
  The reserve card the company wrote from is filled and put on the vacancy (no second card). Replies are read every
  `runner.REPLY_SECONDS` (30 s), oldest first, each once. A "yoʻq" mid-interview is an answer; /stop stops
  everything at any time. HR decides on the web (never the code); on a hire the account sends the onboarding bot's
  one-time `/start emp_…` link: the Staff page's own invite (`onboarding.invite_link`, the hr-materials package's
  `front`, the bot's name from getMe; only the token's hash is kept). No link can be made → the fixed "HR will contact
  you" text, and HR sends the Staff page's link.
- **It writes like a recruiter, not a form** (the same day: «он должен писать как человек»): the model's message is
  the whole reply when the step does not move; the canonical question is pasted once — a rephrase is never followed by
  the original, and a question already shown in the last few messages is never pasted again (a short varied nudge
  instead, `dialog.reask`); a language switch re-asks the current question once in the new language; the "text or
  voice, no rush" hint is said once per conversation (`dialog.without_hint`); /start mid-interview greets, says who
  writes, how many questions are left and about how long, then the question.

**Incoming goes to the recruiter's own chat** (the owner, 2026-11-19: «входящие — в личку рекрутера, не в бота»). The
link candidates are given is `t.me/<the account's username>`, read from the account at the runner's start
(`recruiter.remember_username` → `RecruitingSettings.recruiter_username`, never typed by hand; the settings API gives it
as `recruiterLink` for vacancy texts and posts; no link is made up while it is unknown). Someone who writes to the
account first about a vacancy (`understand.about_job`: «vakansiya boʻyicha», «ishga olasizlarmi», a role's name) gets
a card at once — origin TELEGRAM, `external_ref = dm:<id>`, their Telegram id, @username and first name only, kept
`outreach.DM_DAYS` (30) unless they say «ha» — and the same conversation with its pauses, the consent first; a «yoʻq» to
the consent deletes the card. A greeting alone gets the consent but no card. Adverts, links, offers
(`understand.not_a_candidate`), the account's own contacts and Telegram's scam/fake/verified marks are never answered
and never kept. The candidate bot stays as the spare door (and onboarding's): its "we will write" ends with the
recruiter's link (`dm.hint`).

**Telegram folders by status** (`yollash/papkalar.py`): Yangi (wrote first, no «ha» yet), Suhbat (the conversation is
on), Rezerv (a reserve person the account wrote to, or whose talk ended in the reserve), Nomzodlar (interview done,
HR's decision awaited), Xodimlar (hired), Rad (rejected). Only chats the account has are put in (it wrote to them, they
wrote first, or they talk); one person, one folder (their latest card). `sync` changes only our folders — the ids kept
in `RecruitingSettings.tg_folders`, a folder with our exact title adopted only when no id is kept — and writes a folder
only when its chats differ (a second run writes nothing). Telegram without Premium: 10 folders per account (the owner's
count too: a folder of ours that would be the 11th is not made, `tg_folders.full`, tried again next run) and 100 chats a
folder (the 100 most recently changed cards stay, the rest are only in «All chats», `tg_folders.overflow`); Telegram
refuses an empty folder, so ours is deleted when empty and made again when needed. Every write to a card, a candidate,
a bot chat or an interview pokes the sync (`papkalar.watch`: Django signals), which runs on the account loop's next
beat (≤ 30 s), and every `papkalar.SYNC_SECONDS` (10 min) anyway.

**Ban risk.** Telegram limits or bans user accounts that write to many strangers. Use a **separate SIM** for the
company account (never a person's own), keep the limits low at first, and stop if Telegram warns. Open sources only;
nothing private is collected.

## Keys a person provides (the Connections page, connector `hr-candidates`)

| Key | What | Where to get it |
|---|---|---|
| `HR_CANDIDATE_BOT_TOKEN` | the candidate bot | @BotFather → `/newbot`: a new bot only for candidates, never a staff bot's token |
| `HR_TG_API_ID`, `HR_TG_API_HASH` | the company Telegram account's app | my.telegram.org → API development tools, signed in with the company account's phone |
| `HR_TG_SESSION` | the account's login | on the server: `COMPANY_DIR=… ./manage.py hr_tg_login` (asks the phone, the code Telegram sends and the two-step password; saves the session in `.env`, never prints it). Needs `pip install telethon` (extra `telegram`) |
| `HH_CLIENT_ID`, `HH_CLIENT_SECRET`, `HH_REDIRECT_URI` | hh.uz (read only) | the hh app on dev.hh.ru; then `hrapp hh login` (deploy/README.md); resume search needs the employer's paid access on hh.uz |

Then restart the company. Without a key the part it switches on simply does not run.

## Personal data and retention

A candidate's phone and Telegram id live only in the HR tables (`hr_candidate`, `hr_candidate_card`,
`hr_bot_chat`); never in a group, a log or an agent's answer. Rejected candidates are deleted with everything about
them after `retentionDays` (7–365, default 90; Settings), by the runtime's own `hr-retention` thread once a company day
(`records.purge_expired`, with or without Telegram and the recruiter); the hashes of people who said "no" stay so they
are never written to again.

## Where the other HR lines plug in (decisions/018 → How the lines meet)

- **Materials** (scripts, requirements, skills, company info) belong to the materials line. This line reads them only
  through `yollash/materials.py`: one script, one requirements and one skills file per vacancy — the one whose title
  names the vacancy (so name it: "Kassir skripti"), else the one `search_for("recruiter", <vacancy title>,
  kinds=[kind])` ranks best, else the first of that kind — read whole in order (`search.first`); company information
  as `search_for` finds it; or `materials.use(source)` in tests. No storage of its own. Every title and text is defanged at the adapter
  (`search.defang` + this line's own tags) and goes into a prompt only inside `<material>` tags (`materials.fence` →
  `search.fenced`). Kinds are normalised (script | requirements | skills | company; `age` only from an old source's
  title).
- **Onboarding**: on hire `yollash/onboarding.py` makes the hired person's HR record once (`hire_record`: the same
  rows as the Employees page, status ONBOARDING, legacy id `cand-<id>`, the vacancy's title, department and office,
  the phone they gave; never their answers, scores or Telegram account), then calls the materials line's
  `onboarding.start_for_new_hire("cand-<id>", job_title)`. The card shows STARTED (the lesson's number), PENDING
  (no onboarding materials for the title, no title: what to do) or FAILED (why); each step in its own savepoint, so a
  hire is never undone. The lesson reaches the person once they bind the staff bot through the Staff page's
  `/start emp_…` link.

## Kernel files touched (outside `hrapp/apps/hr`)

- `hrapp/runtime/__main__.py`: starts the recruiting threads after the other loops (guarded: a failure never stops
  the company from starting).
- `pyproject.toml`: the optional extra `telegram = ["telethon>=1.36,<2"]`.
- `hrapp/schema.py` (`Front.candidates`), `hrapp/resolver.py` (checks it, carries it into the plan),
  `hrapp/runtime/telegram.py` (`TelegramGateway.take_candidates`, `_for_candidates`, `handle_updates`) and
  `hrapp/runtime/__main__.py` (attaches `runner.shared_bot` to a front that asks for it): the interview on a staff bot.
