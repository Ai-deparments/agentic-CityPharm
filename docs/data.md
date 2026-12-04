# The company's data on the web pages: connections, spreadsheets and documents

The agents answer from three kinds of data:

- **The company's systems:** sales, the warehouse, a CRM, accounting, HR. A connector reads each system through its
  official API with the company's own keys, at the moment an agent asks.
- **Its spreadsheets:** sales, stock, prices or purchase orders kept in Excel, CSV or Google Sheets. They answer the
  same questions a system would, when the company has no system with an API.
- **Its documents:** rules, price lists, instructions, supplier lists. They are files the agents read.

All three are managed on the monitor (`./bin/agentco ui`), in the **Data** section of the menu: **Connections**,
**Spreadsheets** and **Knowledge**. Code:
- `agentco/apps/pages/services/data.py`: connections, the documents list, the test search;
- `agentco/apps/pages/services/sheets.py` and `agentco/sheets.py`: spreadsheets (with the `spreadsheets` package and its connector `sheets`;
  Google sheets are read by its `gsheets.py`);
- `agentco/files.py`: reading Word, Excel and PDF.

| Page | To see it | To change it |
|---|---|---|
| Connections | `settings.view` | `settings.manage` (owner, admin) |
| Spreadsheets | `settings.view` | `settings.manage` (owner, admin) |
| Knowledge | `company.edit` | `company.edit` (owner, admin) |

Roles and permissions: [web-access.md](web-access.md).

## Connections

Each card is one system and the kinds of questions it answers. One system can answer several: BILLZ answers sales
questions and stock questions.

Above the systems, the **Telegram bots** card lists the company's bots and adds or removes one ([below](#telegram-bots)).

Every system the company's agents use has a card, also the ones company.yaml does not name: the template's choice (a
posting calendar, a sales system in demo mode), the only system that can do something, and the voice systems. Their
first change on the page (keys saved, real data, demo, off, another system) names them in company.yaml. Every
department's systems are here, set once for all of them: **Marketing → Connections** holds only the brands' accounts
and tokens (its Brands block), what each brand lacks for ads and posts, and the seller's Telegram bot
(docs/marketing.md, docs/seller-desk.md). A key such as `GEMINI_API_KEY` is one for the whole company, whichever card
saved it, and every department's agents use the same systems.

Two systems have a card before anything uses them. The spreadsheet system ("Not used yet": its Google key, then a
file or a Google sheet on the Spreadsheets page), and **OpenAI (images)** when the company's agents make pictures
(`creative`) with another system: its card says what it would answer and asks for its API key
(platform.openai.com → API keys). **Connect** checks and saves the key and makes OpenAI answer those questions with real
pictures (`creative` in company.yaml from then on), restarting the company; **Change system** on the creative card
does the same in two steps. The list of such systems is `OFFERED` in `agentco/apps/pages/services/data.py`.

| The card says | What it means |
|---|---|
| **Real data** | The agents ask the system itself, with the company's keys. |
| **Demo data** | The agents get sample data and say so in their answers. Either the company has not connected the system yet, or its real connection is not built yet (the card then says so). |
| **Needs keys** | The system is set to real data, but a key is missing, so the agents' questions to it fail until the key is saved. |
| **Off** | The agents do not ask it. |

Under the name are:

- how many agents use the system, and in which departments;
- each key it needs, with its name in that system: set, or missing (shown red only when the system needs it now);
- when it was last checked and how many of its questions were answered.

### Connecting a system

1. Click **Connect**. The window lists each key, where to find it in that system (for BILLZ: *Settings →
   Integrations → secret token*), and a link to the system's API documentation.
2. Type the keys and click **Check**. The page asks the system each of its questions that only read data, with the
   typed keys, and shows a few rows of the answer. It never runs a question that changes anything. **Check** does not
   save the keys.
3. Click **Save and use real data**. Three things happen:
   - the keys are saved in the company's `.env`;
   - the system answers all its kinds of questions with real data;
   - a running company restarts to use them, which takes a few seconds.

   A key that is already saved shows "set". Leaving its field empty keeps it.

**Check** on a card runs the same check at any time, with the saved keys (or the demo data). The card remembers when
it ran and how it went, in `run/connections.json`, but never what the system answered.

**Switch off**, **Use demo data** and **Change system** are on the card too.

The **Spreadsheets** card is always there, even before any kind of question uses a spreadsheet ("Not used yet"). Its
**Google key** button saves the key Google sheets are read with ([below](#a-google-sheet-instead-of-a-file)); saving it
changes nothing else. Once it is saved, the card shows the e-mail of the Google service account it belongs to, with
**Copy**: each Google sheet is shared with that e-mail. **Change system** picks another system for
the same kind of question (MoySklad instead of BILLZ for stock). The new system uses real data when its keys are saved,
and demo data until then.

The same in the terminal (then `./bin/agentco restart`):

```bash
./bin/agentco check billz --real                             # the real API with the saved key; without --real: the demo
./bin/agentco add moysklad --capability stock --mode real   # MoySklad answers stock questions
```

### Telegram bots

The first card on Connections is **Telegram bots** (`agentco/apps/pages/services/bots.py`, the page's
`connections/BotsCard.tsx`): every Telegram bot of the company, which AI staff member answers in it, and whether its
token is saved (never the token). It lists the main bot, every other Telegram front in company.yaml `fronts:`
(docs/fronts.md; API fronts are not bots and are not listed), and the seller desk's own bot for customers when
`SELLER_BOT_TOKEN` is set (docs/seller-desk.md). A bot's @name shows once it was added here (Telegram's answer is
remembered in `run/bots.json`, names only); a bot added in the terminal shows the name of its `.env` variable instead.

**Add a bot** (`settings.manage`) opens a sheet from the bottom with three steps: the bot's name (how it shows here),
who answers in it (the company's agents by department), and the token @BotFather gave (a new bot: one bot can be
connected only once). **Check and connect** then:

1. refuses a token that is not @BotFather's form, or that is already one of the company's bots (the main bot, another
   front, the seller's), before anything is asked;
2. asks Telegram `getMe` with it (`checks.telegram_bot`, as `agentco front add` and the setup do; nothing else);
3. adds the bot as `./bin/agentco front add <id> --entry <agent> --reach <agent>` does (`agentco/fronts.py
   add_front`, under company.yaml's lock): the id is made from the name ("HR bot" → `hr-bot`; never an id or a `.env`
   name another front or key has, so a bot called "Seller" never takes `SELLER_BOT_TOKEN`), the reach is the agent and
   the team under it in the org tree (a head still hands work to its people; one agent alone reaches only itself;
   a whole department is written as its id), and the access is `members`;
4. saves the token in the company's `.env` as `<ID>_BOT_TOKEN`, and restarts the company so the bot answers at once.

Only people the company has let in talk to these bots: those on **Bot users** (company.yaml `people:`; invite them with
`/invite` in the bot) and staff whose role allows it (docs/permissions.md). The card says so.

**The seller.** Customers are nobody's `people:`, so the seller (`marketing.seller`, or `SELLER_AGENT`) answers them
only through the seller desk's own bot. A bot added for the seller while `SELLER_BOT_TOKEN` is empty becomes that bot:
it is saved by the Marketing page's own code (`Seller.set_bot_token`: getMe and getWebhookInfo, then `.env`), its
conversations are on **Marketing → Messages**, and it needs `seller.manage` too (the sheet says so to someone without
it). Once the desk has its bot, a bot for the seller is an ordinary front, for the company's own people.

**Remove** (asks first) takes a bot and its token away (`agentco/fronts.py remove_front`; people who could use only
that bot are left with none, never with every bot) and restarts the company. The main bot is changed in the setup
(Telegram), not here; the seller's bot needs `seller.manage`.

| Endpoint | Permission | |
|---|---|---|
| `GET /api/data/connections` | `settings.view` | its `bots`: the bots, the agents by department, the seller's agent and whether its bot is set |
| `POST /api/data/bots/add {label, agent, token}` | `settings.manage` (+ `seller.manage` for the seller's bot) | audited `data.bot_added` (id, kind, agent, name, @name, `.env` name) |
| `POST /api/data/bots/remove {id}` | `settings.manage` (+ `seller.manage` for `@seller`) | audited `data.bot_removed` |

### How the keys are protected

- **Never shown back.** The page learns only whether each key is set, never its value.
- **Kept out of commands, files and logs while checking.** A key typed for **Check** goes to a separate process on its
  standard input (`agentco check --json --env-stdin`). It is never on a command line (others on the server can see
  those in `ps`), in a file or in a log.
- **Saved in one place.** Saving writes the key only to the company's `.env`, readable by the company's own user
  (mode 600).
- **Values that could forge a line are refused.** A line break, or both kinds of quotes, could add another line to
  `.env`, so such a value is not saved.
- **A key that is a file is checked, then kept on one line.** The Google key is the content of a `.json` file (pasted,
  or the file chosen; up to 8 KB). Before it is saved, the page checks that it is a Google service account's JSON key
  (`type` service_account, a `client_email`, a `private_key` that is an RSA key) and refuses anything else, saying why
  but never repeating what was sent. It is saved as that JSON on one line. The page never gets it back: it shows only
  the service account's e-mail, worked out on the server from the saved key.
- **Every change is audited.** The `audit` table records who made it and from where (agent `web`):
  - `data.connected` and `data.keys_saved` (the Google key) keep the names of the keys saved, never their values;
  - `data.mode` and `data.switched` record the other changes;
  - `data.bot_added` and `data.bot_removed` keep a bot's id, name and @name, never its token.

### For whoever adds a connector

The window's text comes from the connector's `connector.yaml`:

```yaml
docs: https://docs.billz.io/                # the vendor's API documentation, linked in the window
env_help:                                   # one entry per variable in env:
  BILLZ_SECRET_TOKEN:
    label: {en: "Integration key", uz: "Integratsiya kaliti"}
    where: {en: "BILLZ → Settings → Integrations → secret token", uz: "BILLZ → Sozlamalar → Integratsiyalar → maxfiy kalit"}
    secret: true                            # false: an account id or an address, typed in clear
    example: ""                             # the field's placeholder, for values that are not secret
    file: ""                                # ".json": the key is a file's content (a box to paste it in, or the file)
```

The catalog check refuses an `env_help` entry for a variable that is not in `env`. After a change, run
`make web-catalog docs`. How to build a connector: [integrations.md](integrations.md).

## Spreadsheets

Many companies keep their sales, stock or prices in Excel and have no system with an API. A spreadsheet then answers
the questions a POS would. The agents ask as usual (`pos:sales_summary`, `stock:stock_levels`), and the answer comes
from the company's own file instead of demo data.

| Table | What it holds | Its columns (* needed) | What the agents get from it |
|---|---|---|---|
| **Sales** | One row per sale, or per product and day. | date*, product*, amount*; quantity, branch, receipt, code, currency | Branches; sales by branch and period with the best products; product search when there is no price list. |
| **Products and prices** | A price list. Adds to Sales. | product*; price, code, currency | Product search with prices. |
| **Stock** | What is on hand. | product*, on hand*; branch or warehouse, code, reserved, in transit, as-of date | Stock levels. With Sales (and its quantity): slow movers. |
| **Purchase orders** | Orders to suppliers, one row per product line. Adds to Stock. | order number*; date, supplier, branch, product, ordered, received, status | Purchase orders with their lines and status. |

### Using a spreadsheet

1. Data → **Spreadsheets** → **Use a spreadsheet** on the card.
2. Drop the `.xlsx` or `.csv` file (up to 20 MB), or choose one already uploaded. (Or choose **A Google sheet**:
   [below](#a-google-sheet-instead-of-a-file).)
3. The page finds the header row, skipping a title line above it. It guesses each column from its name, in English,
   Uzbek or Russian (Date, Item, Amount; Sana, Mahsulot, Summa; Товар, Остаток), and shows a few of each column's
   values under the choice. Change any guess. The columns marked "needed" must be chosen.
4. **Check** reads the file and asks it the agents' questions, the way the agents will (`agentco check sheets
   --config-stdin`, in a separate process). It shows how many rows were read, which were left out and why, the dates
   covered, and each question's answer. Nothing is saved.
5. **Save and use** writes the mapping into company.yaml (the `spreadsheets` package's settings). For Sales or Stock,
   the spreadsheet also becomes the system for those questions, with real data. A running company restarts to use it.

### A Google sheet instead of a file

A table can be a Google sheet. It stays in Google: the agents read it through Google's official Sheets API, with a
Google service account the company makes for this and shares the sheet with as **Viewer**. Never a public link
("Anyone with the link"), never a copy kept.

**Once: the Google key** (about five minutes in Google Cloud)

1. Open the Google Cloud console (console.cloud.google.com) with the company's Google account and choose a project, or
   make one (a name like "agentco").
2. **APIs & Services → Library → Google Sheets API → Enable.**
3. **IAM & Admin → Service accounts → Create service account.** Give it a name (like "agentco-reader"); it needs no
   roles. Click **Done**.
4. Open the new account → **Keys → Add key → Create new key → JSON → Create.** A `.json` file downloads. It is a key:
   keep it private, and never send it in a chat.
5. On the monitor: Data → **Connections** → the **Spreadsheets** card → **Google key**. Click **Choose the .json
   file** and choose it (or open it and paste what is in it), then **Save the key**. The card now shows the service
   account's e-mail (`…@….iam.gserviceaccount.com`) with **Copy**.

**Each sheet**

6. In Google Sheets, open the sheet → **Share** → paste that e-mail → **Viewer** → **Send**.
7. On the monitor: Data → **Spreadsheets** → **Use a spreadsheet** on the card (Sales, Stock …) → **A Google sheet**.
   The dialog repeats the e-mail to share it with.
8. Paste the sheet's address from the browser (`https://docs.google.com/spreadsheets/d/…`). **Range** is optional:
   `Sotuv!A1:F` reads only those columns of the sheet *Sotuv*; empty reads the first sheet (or the one the address
   points at). Click **Read the sheet**.
9. From here it is the same as a file: the header row is found, the columns are guessed (Google gives dates as day
   numbers; the page shows them as dates), change any guess, **Check**, then **Save and use**.

A change in the sheet reaches the agents within a minute (the rows read are kept for a minute; Google allows 60 reads
a minute per service account). There is nothing to upload and no restart. The card says when the sheet was last read,
and **Open in Google Sheets** opens it; **Columns** maps it again.

When a sheet cannot be read, the page says why and what to do:

| The page says | What to do |
|---|---|
| Google Sheets is not connected yet | Save the Google key on the Connections page (**Open Connections**). |
| … is not shared with the service account | Share the sheet with the e-mail shown, as Viewer. |
| The service account sees no Google sheet … | Check the address, and share the sheet with the e-mail. |
| The Google Sheets API is not turned on … | Enable it in the key's project (step 2), then try again in a few minutes. |
| … is an Excel file kept in Google Drive | Open it → File → Save as Google Sheets, share the new sheet, use its address. |
| Google refused the saved key | The key was deleted in Google Cloud (or the server's clock is wrong): make a new key and save it. |
| Google Sheets allows no more reads just now | Wait a minute. |

### Keeping it up to date

**Upload a newer file** on the card replaces the file in place. The agents read the new rows from their next question,
without a restart. The new file must still have the columns in use; a renamed or missing column is refused by name,
and then **Columns** maps the new file. Copying a newer file over the old one in `<company>/sheets/` works too.

**Stop using** sends those questions back to demo data, until another system is chosen on the Connections page. The
file stays, listed under the cards with what uses it; an unused file can be deleted there.

### What the agents get

- **Numbers** as people write them: `12 500,50`, `1,250.50`, `(300)` (= −300), `15 000 so'm`.
- **Dates** as Excel stores them, or written as 06.10.2026, 6/10/26 (day first) or 2026-10-06.
- **Rows left out:** a row whose needed value is empty or unreadable, and a total line ("Jami", "Итого", "Total"). The
  card says how many, and in which row the first unreadable value is.
- **The source:** every answer names the file, the sheet and when the file was saved. A sales question about dates
  the file does not cover says which dates it does cover.
- **Missing data:** a question the spreadsheets cannot answer (purchase orders without that table) says it is not
  there, and the agent passes that on. It is never demo data.
- **Formulas:** Excel stores a formula's last value, so save the file in Excel before uploading it.

### The same without the page

Put the file in `<company>/sheets/`, write the mapping into company.yaml and restart:

```yaml
packages:
  spreadsheets:
    config:
      tables:
        sales: {file: savdo.xlsx, sheet: Sotuv, columns: {date: Sana, product: Mahsulot, revenue: Summa, quantity: Soni, branch: Filial}}
        stock: {source: {google: "https://docs.google.com/spreadsheets/d/…", range: "Qoldiq!A1:D"}, columns: {product: Товар, quantity: Остаток}}
connectors:
  pos: {use: sheets, mode: real}
  stock: {use: sheets, mode: real}
```

A Google sheet also needs the key in the company's `.env`: `GOOGLE_SERVICE_ACCOUNT_JSON=` and the `.json` file's
content on one line (or that content in base64).

```bash
./bin/agentco check sheets --real --capability pos     # the agents' sales questions, answered from the file
```

The kinds of tables, their columns and the names guessed for them are in
`marketplace/packages/spreadsheets/tables.yaml`. Changes on the page are audited: `data.sheet_uploaded`,
`data.sheet_saved` (with the file, or the Google sheet's id), `data.sheet_replaced`, `data.sheet_removed` and
`data.sheet_deleted`.

## Knowledge

### Adding documents

Drop files on the page, or choose them. **For** sets who reads them:

- **Everyone**: every agent.
- **One department**: only that department's agents and leadership.
- **Laws**: codes and laws saved from lex.uz (below), the only law the legal agents cite.

Each file can be up to 20 MB.

| File | What the agents get |
|---|---|
| Word (`.docx`) | The text, with headings as headings and tables row by row. |
| Excel (`.xlsx`) | Every sheet, row by row under its header row. Dates come as dates (2025-10-06) and numbers as numbers. |
| PDF | Its text. A scanned PDF (pictures of pages) has no text and shows "no text in it"; save it as Word or text first. |
| `.csv` | Rows under the header row. Commas, semicolons or tabs; UTF-8 or Windows-1251. |
| `.md`, `.txt` | The text. UTF-8 or Windows-1251. |

Old Office files (`.doc`, `.xls`) and pictures are not read: save them as `.docx` or `.xlsx`.

Files copied into the company's `knowledge/` folder on the server work the same way. Use `knowledge/<department>/`
for one department. The page lists them with the uploaded ones.

### Laws for the legal department

lex.uz has no API, and its pages are never read by the platform. A person saves the codes and laws the company needs
from lex.uz (the Labour Code, the Tax Code …) as Word, PDF or text, names each file after the law
(`Mehnat kodeksi.pdf`), and adds them **For: Laws** (the server folder `knowledge/law/`). The legal tools (`lexuz`,
real mode) split them into articles ("161-modda.", "Статья 161.", "Article 161."), search them, and quote an article
with the file's lex.uz link and the date the copy was saved. A file with fewer than three articles is not taken as a
law text. Law changes come from lex.uz's official RSS feed (`law_updates`); when a code changes, save it again and
upload it over the old file. A legal agent cites only articles its tools returned, and the engine checks every one
before the answer goes out (docs/departments.md → What each agent answers from).

### When the agents see them

The knowledge package reads new and changed files when the company starts, and every hour after that. **Read now**
reads them at once. Each file shows its state:

| State | What it means |
|---|---|
| Waiting to be read | New or changed since the last reading. |
| Read · N passages | The agents find it. A passage is a few paragraphs, or a group of rows under their header. |
| Read · no text in it | Read, but nothing to find. Usually a scanned PDF. |
| Couldn't read | The reason is shown: damaged or password-protected, too big when unpacked, or `pypdf` missing on the server. |

### What would an agent find?

Type a question the way an employee would ask it, and choose whose agent is asking. The page shows the passages the
knowledge search returns. The top ones, as many as the package's `top_k` (3 by default), are marked **goes into the
answer**. This is the same search the agents use, with the same department rule. Use it to check two things:

- a new price list is found;
- HR's files stay inside HR.

### Limits

- Word and Excel files are zip archives. The page refuses one in any of these cases:
  - it would unpack to more than 200 MB;
  - it is an Excel file with more than 200,000 rows;
  - its XML declares a DOCTYPE.
- File names cannot contain folders or start with a dot. Only the types above are accepted.
- **Delete** removes the file from the server. Its passages go at the next reading.
- Uploads and deletions are audited with who made them: `data.document_added` and `data.document_deleted`.

## Next

- **More kinds of tables:** attendance, bank statements and customers.
- **A generic connector for an API not in the catalog,** such as a CRM.
