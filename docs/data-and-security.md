# Data and security

## Where data lives (per client server)

| Store | What | Notes |
|---|---|---|
| The company's PostgreSQL database (`DATABASE_URL` in its `.env`; its own role and database, [database.md](database.md)) | audit log (questions and answers), approvals, model usage and cost, agent memory, follow-ups, schedule claims, invites, the documents' search index | back up with `pg_dump`; never a file in a project folder |
| Connector copies | only what each connector's `data_policy.copies` declares | shown in every `plan` |
| Open Executive volume (if used) | its decisions memory, chats, uploaded documents, vector index | no encryption at rest in OE |
| `.env` | API keys and bot tokens | never in git; file mode 600 |
| `telegram_contacts` (in the company's database) | who wrote to the company's bots in a private chat: Telegram ID, @username, the name Telegram shows, when and how often — never what they wrote | for the Bot users page (docs/permissions.md); someone without access is deleted 90 days after their last message |

Rule for every connector: questions about "now" read the system live; anything needing history goes to the DWH on a schedule, with a stated retention period. Personal data is copied only when a role needs it (`personal_data: true` in the connector file).

## Rules the platform enforces

- A Claude **API key per client**, billed to that client; or, when the owner chooses it, the Claude subscription
  signed in on the server (its limits are the subscription's; whether Claude learns from the conversations is that
  account's privacy setting).
- Approvals for money and for any tool that changes outside data, checked in code.
- A daily model budget per company (on an API key).
- Per-agent tool allowlists; delegation only down the tree.
- Telegram: nothing unknown people write in private chats reaches an agent (the bot only says, at most once a day, that their request is waiting for the owner); bots are ignored.
- Voice ([voice.md](voice.md)): a cloud speech connector sends each voice message out for that one request (OpenRouter
  then Google, ElevenLabs or Groq), and voice answers send the answer's text to Google, through OpenRouter
  (`openrouter-tts`) or directly (`gemini-tts`, with `store: false`). Voice is on in every company, through
  OpenRouter both ways unless it chooses otherwise (the owner's decision, 2026-11-02), so the client is told this when
  the platform is installed; it works only once the company's own OpenRouter key is saved. Neither the audio nor the
  voice answer is kept on the server; `whisper-local` keeps voice messages on the server entirely, and `voice: {agents:
  []}` switches voice off.

## What the model never sees: people's details are masked

People's personal details never reach the AI model — neither Claude through the API nor the Claude Code subscription
(the owner's decision, 2026-10-20). Business figures do: the model needs sales, stock, prices and amounts to answer.
It is done in code at the one place where everything goes to the model and comes back (`Engine._turn`, with
`agentco/runtime/masking.py`), so it holds for every agent, every connector and package, and both model providers. No
prompt decides it; the agents are only told how to use the placeholders.

What the model reads instead of the real value, one placeholder per distinct value for the whole question (every agent
of a delegation sees the same one), numbered in the order they appear:

| Placeholder | What it replaces |
|---|---|
| `[EMPLOYEE_n]`, `[CUSTOMER_n]`, `[PERSON_n]` | a person's name: from a field that names a person (employee, xodim, сотрудник, seller, responsible, manager · customer, client, buyer, mijoz, xaridor, клиент, patient, contact · full_name, first_name, last_name, fio, фио, ism, familiya, имя, author, user_name …, and `name` inside such a record or list), and then the same name anywhere in the question |
| `[PHONE_n]` | a phone: a phone field, or a phone in any text (+998 90 123 45 67, 90 123 45 67, (90) 123-45-67, 998901234567, +7 916 123-45-67; a bare 901234567 only in free text) |
| `[EMAIL_n]` | an e-mail address |
| `[ADDRESS_n]` | a person's address (address, manzil, адрес, street …) — not a branch's or a supplier's |
| `[CARD_n]` | a card number: a card field, or 16 digits in any text that pass the Luhn check |
| `[ID_n]` | a passport (two capital letters and 7 digits) or a PINFL/JSHSHIR (14 digits that begin like one), in a field or in any text |
| `[BIRTHDATE_n]` | a birth date field |
| `[PRIVATE_n]` | gender, marital status, citizenship, health, religion, photos |

Where it is masked: the system prompt (the company's description, an agent's instructions), the person's message and
who sent it, the conversation's history, the documents packages add, and every tool's answer — connectors', packages',
and the platform's own (`recall`, `search_history`, `explore`, a colleague's answer). The names it knows before any
system answers: the staff list, company.yaml `people:` (the owner included), the person asking, the conversation's
senders, and people the systems named in the last questions (kept in memory only, never written down; gone when the
runtime restarts). A name is found with the endings people add (Lolaga → `[CUSTOMER_1]ga`, Азизу), and each word of a
full name on its own too (Saidova).

Never masked: numbers and amounts, dates (birth dates are), products, branches, departments, companies and suppliers
(fields named so, and an organisation's name in a customer's field: "Agro Trade MChJ"), the company's own name, its
locations, its departments' and agents' names and the agents' personas (a person with the same first name as a persona
keeps that first name in free text), ids, codes, barcodes and links. Salaries stay figures: next to `[EMPLOYEE_3]`
they say nothing about who.

On the way out, the real values go back in: in the answer the person reads, in the inputs of the tools the model calls
(a connector gets the real customer name and phone), and so in everything those keep or send — `notify`, `remember`
(notes are kept real and masked again when recalled), approvals and their summaries, follow-ups. A placeholder the
model makes up that maps to nothing stays as written. The answer check (decisions/014) compares the real answer with
the real tool results. The monitor, the conversations and the audit keep the real text, as before; each question with
something masked adds one audit row `masked` with how many values of each kind (`{"CUSTOMER": 2, "PHONE": 1}`), never
a value.

The honest limit: a name that appears only in free text — typed by a person, in a document, in an earlier answer or a
note — and was never seen in a system's answer, the staff list, `people:` or a recent question is not recognised as a
name and reaches the model. The other way round, a known first name that is also an ordinary word (Umid, Bahor) is
masked wherever the word appears; the person still reads the word, only the model sees a placeholder. Phones, e-mails,
cards, passports and PINFLs are recognised in any text. Retroactive within
a question: once a system names a person, every later model call of that question masks that name everywhere, the
person's own message included.

Switch: company.yaml `privacy: {masking: true}` is the default; `masking: false` sends everything as it is, exactly as
before.

**Pictures are not masked.** A tool that shows the model pictures (watch_video's frames of a video, a carousel's
slides; docs/marketing.md → Watching videos; the seller desk's look_at_picture and look_at_post, docs/seller-desk.md)
sends them as they are: a face, a name or a phone number on screen reaches the model. They are never kept (not in the
conversation, a log or the evidence; the audit only counts them).

## Findings from the code audit to fix in the old projects

These are in the old source projects, not in this platform. Which project has which is kept by the platform team,
outside every repository. Fix them before a module is moved here, and never bring them in:

- Bot tokens pasted into a chat: rotate them.
- Scripts and services that fall back to a development password or secret when a variable is unset.
- `.env.example` files holding real-looking passwords.
- An agent running with `bypassPermissions`, with its safety hooks written but not wired.
- People's identifiers kept in plain text in notes.
- Many agents of several companies sharing one Claude token, one Unix user and one secrets folder.
