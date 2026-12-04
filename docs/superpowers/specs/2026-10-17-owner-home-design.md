# The owner's home page: how the business is going

Status: design, waiting for the owner's approval. Date: 2026-10-17.

## Why

The owner (CEO) of a client's business wants to **watch how the business is going**, not run it. In their words:
"everything must be under his hand, under his control, and it should be simple"; "they are not interested in what
people are speaking about … they may need it, but it is 1%: they mostly want to monitor their business"; "minimal when
he sees it at first, but descriptive when he wants". It follows the platform's principle that departments run
themselves and the CEO is not given tasks or pinged with details, but gets any data the moment he asks
(memory: departments-run-themselves).

Today the web pages' home (`/`, the monitor) shows conversations: who asked the bot what and how it was answered.
That is the 1%. The new home shows the business itself; the conversations move to a back page.

## Who it is for

The owner, on any device (phone first, also a large screen). Other web accounts see it when their role gives the
permission (a director, a manager). It is not for the people who talk to the bots.

## Goals

1. **A home page that answers "how is my business today?" at a glance**: three big numbers, each with its comparison
   and an up/down arrow; a short "needs attention" list that is empty (hidden) when nothing is wrong; a second row of
   smaller numbers.
2. **Detail on demand**: tapping any number opens what is behind it (by branch, by product, by day; the list of late
   people; the low-stock products), with a plain chart where it helps.
3. **Ask anything**: a chat box on the home page, like ChatGPT/Google: the owner asks in their own words ("why are sales
   down at Chilonzor?", "a presentation of each department's spending this month") and gets the answer there, with
   tables, charts and, later, a presentation to download. Behind it is the same CEO agent and delegation as in
   Telegram, with the same rules.
4. **Live**: while the page is open the numbers stay current (a sale at 14:05 shows a few moments later); no reload,
   no button.
5. **The owner shapes their page**: hide a block they don't care about, add one they want, change the order.
6. **Nothing hard-coded for one business**: which blocks exist comes from what the company has connected. A shop with
   BILLZ sees sales and stock; a company with the staff list and check-in sees attendance; a new connector that answers
   a capability brings its blocks with it.

## Non-goals

- Approving, assigning or doing work from this page. Approvals stay in the departments (docs/permissions.md →
  Approvals). The page may *mention* that something waits too long; it never makes the owner the one who acts.
- Reading conversations as the main view (that page stays, one level down).
- Changing any data from the home page.

## Anti-goals (a failure even if it works)

- Fake or demo numbers presented as the business's own. Only real data on this page (see Defaults).
- A wall of charts; a page that needs explaining.
- Numbers that disagree with the source system (BILLZ, the bank): every number is the source's answer, never the
  model's arithmetic.
- A slow page, or a page whose every view costs AI money.
- Personal data: no salaries per person, no phones, no addresses, no coordinates (memory: personal-data-never-leaks).
  Names of late/absent staff are fine (the staff list keeps names). Staff costs only as totals that never reveal one
  person's pay (a department too small to hide one person's pay is not shown separately).
- Pinging the owner (no notifications from this page).

## Constraints (from CLAUDE.md, binding)

- React page in `frontend/` built into `agentco/apps/pages/static/app/` and committed; CSP `'self'`, no CDN, no
  inline script/style; charts drawn in our own code (SVG) or a library bundled by Vite, never loaded from outside.
- Every page and API route names its permission; code checks permissions, never roles; staff sign in with web
  accounts; EN + UZ for every text.
- Agents and pages ask capabilities, never vendors; a capability's questions and answer shapes are its contract.
- A front never calls `engine.run` itself: questions go through `CompanyAPI` with the asking person's rights.
- The company's clock for "today", "yesterday", "same time last week".
- Reads for a page go through managers on a read-only store where the page only reads.
- Demo data is always marked as demo and never shown as the company's.

## How it works (decided)

### Blocks come from the capability contracts, not from the page

A block is a capability question read without the model: fast, free and exactly the source's numbers. Each capability
that has something worth watching describes its blocks in its contract (`marketplace/capabilities/<cap>.yaml`, a new
section, e.g. `pulse:`): the question to call and its arguments (e.g. `pos:sales_summary` for today), which field is
the headline number, its unit, what it is compared with (same time last week, yesterday), which direction is good,
what the breakdown is (`by branch`, `by product`), and when it belongs in "needs attention" (e.g. stock below its
minimum). The platform's own data (AI cost against the budget, approvals waiting, unverified answers, attendance from
the check-in package) describes its blocks the same way. The page draws whatever blocks the company's connected
capabilities offer; no block names a vendor.

### The runtime collects; the page reads

The runtime (which already holds the connectors and the company's keys) collects each block on a schedule suited to
it (sales every few minutes in working hours, bank balances less often, within each connector's own rate limits) and
stores each collected value with its time and breakdown in the company's database (a new table, through a model and
manager like every table): the latest value is what the page shows, and the kept history is what it compares with.

**Comparisons (decided after review; my call).** The contracts answer whole days, not "up to 14:05", and bank and
stock answer only "now". So: a comparison with a whole past day (yesterday's sales, last week's same day in full) asks
the source for that date; "same time last week" and "by hour" come from the platform's own kept history (the value
collected nearest to that moment a week ago; the hourly shape from the day's collected values). Until a week of
history exists, or for a moment the runtime was down, the arrow is grey with "not enough history yet", never a guess.
The difference and the percentage are computed by the platform from two of the source's numbers, never by the model.
No contract change is needed for phase 1; a connector that can answer "up to a time" may add it later. The web page only reads that table (read-only store) and is told of new values live (the
pages already stream events). Opening the page never calls an outside system and never costs AI money. Each block
shows when it was last updated; a system that fails shows its last value with "not updated since 14:05", never zero.

### Defaults (the owner can change them)

Only blocks backed by a system connected **for real**. A company with nothing connected yet sees an empty state that
says which systems to connect (link to Connections), not demo numbers.

**Top row: three big numbers**, the first available of each:
1. **Sales today** vs the same time last week (pos `sales_summary`; else won deals in the CRM; else income from
   accounting).
2. **Money**: cash in the bank today (bank `balances`); else this month's profit (accounting `profit_and_loss`).
3. **People**: at work now · late · absent (attendance `attendance_day`).

**Needs attention** (shown only when there is something): stock running out (stock), cameras offline (cctv), open
defects (inspection), an approval waiting more than a day in some department (for the owner to know, not to decide),
an answer the platform could not verify (flagged answers).

**Second row** (if connected): ad spend and results today (ads `campaign_stats`), CRM deals in progress (crm `deals` /
`pipelines`), AI cost today against the daily budget (the platform's own spending).

A block's comparison and arrow: green when the change is in the good direction, red otherwise, grey when there is
nothing to compare with yet.

**Stock running out (decided after review; my call).** No system gives a minimum today, and the home page changes no
data, so the rule is days of stock left: a product whose stock covers fewer than 7 days of its sales over the last 30
days (stock `stock_levels` with pos `product_sales`) is running out; the number of days is a setting with that default.
A connector whose system has its own minimum may give it later, and then it is used instead.

**Currencies (decided after review; my call).** Amounts are never converted (a rate would make a number that is not
the source's). The big number is the company's main currency (UZS for an Uzbek company: company.yaml's currency, else
the currency with the largest amount); other currencies show as a small line under it ("+ $1,240"). The arrow follows
the main currency.

### Detail on demand

Tapping a block opens its detail: the breakdown table, a simple chart where it helps (sales by hour or by day, by
branch), the time of the data and its source system, and **"Ask about this"**, which puts a question about that block
into the chat box.

### The owner shapes the page

Hide, add and reorder blocks; kept per web account in the database. "Add" lists every block the company's connected
systems offer.

### The chat box

Under the blocks, always there. A question goes through `CompanyAPI` as the person linked to the signed-in web account
(the owner's account is the owner; any other account needs an explicit link to a `people:` entry, made by someone with
`people.manage`), so the same `can_ask`, budgets, license and grounding check apply as in Telegram; it is kept as a
conversation like any other (a web chat). While the answer is being made the page shows its progress live (which
department is being asked, which system is read), as the test board does; the answer appears once it has passed the
grounding check, so the owner never watches text that is then corrected (decided after review; my call). Answers can
contain tables (shown as tables) and charts (the agent returns a chart as data in a defined shape; the page draws it);
a presentation to download comes in phase 3.

**Which web account asks as whom (decided after review; my call: a security rule).** Holding the web role "owner" does
NOT make an account the owner in the chat. A web account asks as a person only through an explicit link stored on the
account (a column on `web_users`): the first account the setup makes for the owner is linked to company.yaml's owner;
any other link is made by someone with `people.manage`, audited; an account without a link sees the blocks but not the
chat box.

### Permissions

New: `business.view` (see the home page and its details) and `business.ask` (use its chat box; spends the company's
budget). The owner's web role has both. The conversation monitor keeps `monitor.view`.

### Phases

1. The home page: blocks from the contracts, collected by the runtime, live; detail on tap; hide/add/reorder; the
   conversation monitor moved to its own page.
2. The chat box on the home page (web chat through `CompanyAPI`, streamed, tables).
3. Charts in answers and presentations to download.

Each phase is usable on its own and goes to the owner before the next starts.

## Left to the builder

The visual design (within the existing pages' look), the exact `pulse:` format, collection intervals per capability,
the table schema and its indexes, how the page is told of new values, the chart drawing, how blocks lay out on a phone
versus a large screen, and the empty and error states' wording (EN + UZ).
