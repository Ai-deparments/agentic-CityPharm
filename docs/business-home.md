# The owner's business page

The home of the web pages (`agentco ui`, `/`) for whoever holds `business.view`: how the business is going, at a
glance. Departments run themselves; the owner watches and asks. The conversations (who asked the bot what) are one
level down, under **Conversations** (`#live`, `monitor.view`). Design: `docs/superpowers/specs/2026-10-17-owner-home-design.md`.

## What the owner sees

- **Three big numbers**, the first available of each:
  1. **Sales today**, compared with the same time last week: the till system (pos), else deals won in the CRM, else
     income from the books.
  2. **Money**: cash in the bank, compared with yesterday's close; else this month's profit from the books.
  3. **People**: at work now (came and not gone yet), from check-in attendance.
- **Needs attention**, only when something is wrong: people late today, stock running out, cameras offline, open
  defects, approvals waiting more than a day in some department (to know, not to decide), answers the platform could
  not verify.
- **A second row**: ad spend since yesterday (Meta counts yesterday and today), deals in progress, the AI's cost
  today against the daily budget.
- **A tap on any number** opens what is behind it: the breakdown its system gave (by branch, product, account…),
  today's readings, the last 30 days' closes, the source and when it was read.
- **Customize**: each account hides what it does not need, orders its second row, and adds any other block of the
  company to it (`pulse_layouts`, audited `business.layout`).
- **Not answering yet**: blocks of a connected system with nothing to show now (never answered, or yesterday's
  "today") are named in one line with a link to Connections, instead of disappearing.
- **Live**: the page loads again by itself when the runtime keeps a newer reading.
- With nothing connected for real, the page says so and links to Connections. Never demo numbers.

Arrows: green when the change is the good way (sales up, late people down), red otherwise, grey with "not enough
history yet" until there is a reading near the same moment a week ago (or yesterday's close). Amounts are never
converted: the big number is the company's currency (company.yaml `company.currency`, UZS by default), other
currencies small under it. Each card says when it was read. A value that is old (more than three of its block's intervals
and 30 minutes) or whose system did not answer lately shows "not updated since 11:00" (with the date on another day),
never zero, and is compared with the week before its own moment. A day's number read on an earlier day ("Sales today"
after midnight) is never shown as today's.

## Where the numbers come from

The runtime's own collector thread (`agentco/pulse/collect.py` `pulse_tick`, every 30 seconds, never inside the
scheduler's loop, nothing on an ended license) calls each block's contract question directly — no model, no AI cost — only for systems connected **for real**, each at its own interval, and keeps
every reading in `pulse_readings` (the `pulse` app). The web page reads only that table, on the monitor's read-only
store: opening it never calls an outside system. A demo answer is never kept; a failure is kept as its kind only
(`unavailable`, `error`, an exception's type), audited once when it starts (`pulse_error`). After midnight a block that
compares with a whole day records yesterday's close once it is known (asked of the source for that date, or the last
good reading of yesterday; a failure is tried again at the next collection and never marks today's value stale). One
collection asks each question once, however many blocks read it. Readings are kept 400 days (the nightly upkeep forgets older ones).

"Stock running out" is computed, not read: products whose stock (stock `stock_levels`, every branch together) covers
fewer than 7 days of their sales over the last 30 days (pos `product_sales`, up to 500 products). Never sold, or stock
unknown: not counted; a list the system cut ends with "…".

## Blocks are part of the contracts

A capability's contract (`marketplace/capabilities/<cap>.yaml`) lists its blocks under `pulse:` (schema
`PulseBlock`): the question and its arguments (`{today}`, `{yesterday}`, `{days_ago:N}`, `{month}`), where the number is
in its answer (`value`: `summary.present`, `branches[].revenue` summed per currency, `accounts[].balance@currency`,
`count(people[status=present|late,check_out=null])`; a breakdown's rows may be filtered the same way:
`cameras[online=false]`), `currency` (a path to the answer's one currency), `unit`, which way is `good`,
what it is compared with, its `slot` (sales, money, people, attention, second) and `rank`, `every` minutes,
`attention_when`, and its `breakdown`. tests/test_contracts.py checks each block reads its own question's demo answer.
A new connector of a capability brings its blocks with it; a new kind of block is a contract edit, not a page change.

No personal data: blocks give amounts, counts and names, as their contracts say (docs/integrations.md → personal data).

## The heart: is Claude connected

The agents think with Claude: the company's Claude subscription (`llm.provider: claude-code`) or an API key. Either can
stop working (a subscription's sign-in expires, setup was skipped, a key is revoked), and then every agent stops. The
page shows it as its heart (`frontend/src/pages/monitor/home/Heart.tsx`):

- **Connected:** a calm card in the middle of the page, under the big numbers: the plug seated in the core, the core
  beating, the AI staff flowing in to it.
- **Not connected:** the card moves to the top of the page: the plug pulled out, the core grey, the agents still, and
  since when. Whoever may change keys (`settings.manage`) gets **Connect Claude** and **Check again**; others are told
  to ask the owner.
- **Usage limit reached:** signed in, but the subscription's usage limit ran out (or an API account's credit): the card
  goes to the top with the plug still seated and the core resting amber, says when it comes back (Claude's own reset
  time, on the company's clock), and offers **Connect an API key** to keep going now. A free check cannot see a limit,
  so the engine records it when a model call is refused for it (`provider.record_limit`: the `llm_down` switch flipped by
  `limit:<reset>`, audited `llm_limit`) and tells the owner on Telegram at once, then every 12 hours. Check again leaves
  it as it is; after the reset time the scheduler makes one tiny Haiku call (`scheduler._limit_watch`) and, when it
  answers, clears it and tells the owner the agents work again. A new API key or a new sign-in clears it at once.

**Connect Claude** offers three ways (`apps/pages/services/connect.py`, every change audited `provider.*`, names only):
the **Claude subscription**, where the server runs `claude auth login` as the company's own user, the page shows Claude's
sign-in link, the person signs in in their own browser and pastes back the code Claude shows them, and the login lands
in that user's `~/.claude`; a **setup token**, made with `claude setup-token` on any computer signed in to the
subscription (it lasts a year), checked by one tiny `claude -p` call on the cheapest model (nothing free can tell) and
saved as `CLAUDE_CODE_OAUTH_TOKEN`, which the runtime hands to its own `claude` processes and no other Claude variable
(`llm.clean_env`); or an **API key**, checked for free first and saved only when Anthropic accepts it. The choice goes
into the company's `.env` (`LLM_PROVIDER`, and the key or token, through `envfile.write_env`: never in a log, an audit
row or an answer), and the runtime's `LiveLLM` uses it from the next question, with no restart. A new sign-in empties
a token (a token would win over it).

**Disconnect** (on the card while connected, after a confirmation; `settings.manage`, audited `provider.disconnected`)
cuts Claude off so another account can be connected: the API key, or the subscription's token, is emptied in `.env`
(emptied, not removed: the runtime read `.env` when it started, and an empty value is what overrides that), this
server's sign-in is ended (`claude auth logout`), and the heart goes down at once. The owner's down reminders follow
as for any fall, until something is connected.

A setup token says "signed in" to the free check whatever Claude thinks of it, so a revoked or expired one shows only
when a model call is refused (401): the engine then puts the heart down at once and tells the owner
(`provider.record_rejected`, the switch flipped by `rejected`), and the watch knows it is back only by one tiny call
(`provider.probe`), never by the free check or **Check again** alone.

**The server watches it** (`agentco/provider.py`, `scheduler.provider_watch`): a free check (`claude auth status`, or
the Models API; no tokens) at most every 15 minutes. The moment it fails, the owner is told on Telegram, then again
every 12 hours until it is connected, and once more when it is back (`MESSAGES` `llm_down`, `llm_back`). The state is
the `llm_down` switch (operations 0004), which the page reads (`GET /api/business/provider`). A runtime with nothing
connected still starts, so the owner can be told.

## Who sees it

`business.view` (the owner has every permission; the admin and viewer roles get it from `pulse.0001`). An account with
only `business.view` sees the business page and the pages' labels (`/api/monitor/meta`), never the conversations,
people, insights or costs.
