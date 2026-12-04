# The seller desk (Marketing → Messages)

Customers write to the company's seller on **Telegram** (the seller's own bot), **Instagram Direct** (each brand's
account) and **amoCRM's chats** (any messenger amoCRM connects: [below](#amocrms-chats)). The AI seller (`marketing.seller`, which answers from the company's [seller guide](seller-guide.md)) answers
them; staff watch every conversation on the web pages under **Marketing → Messages**, answer from there, take a customer
from the AI and give them back, and handle the orders, leads and handoffs the seller saved. The page is laid out as the
sales panel of the owner's marketolog project, in the platform's design system.

Code: `agentco/apps/seller/` (tables, channels, the runtime's desk, the webhooks, the lead forms), `agentco/apps/pages/services/seller.py`
and `views/seller.py` (the pages' API), `frontend/src/pages/monitor/seller/` (the page), the `seller-desk` package
(`marketplace/packages/seller-desk/`: the seller's own tools). The runtime starts the desk after the Telegram fronts
(`agentco/runtime/__main__.py`: `seller.desk.start`); a company without the package or its keys starts as before.
Tests: `tests/test_seller_desk.py`, `tests/test_seller_amocrm.py`, `tests/test_seller_brands.py`,
`tests/test_seller_evening.py`, `tests/test_seller_workers.py`, `tests/test_lead_forms.py`.

## How a customer is answered

1. **Telegram**: the runtime polls the seller's bot (`SELLER_BOT_TOKEN`, long polling; never one of the company's own
   front bots). **Instagram**: Meta sends Direct messages and comments to `https://<the seller front's address>/webhook/instagram`;
   every POST is checked against Meta's signature (`META_APP_SECRET`) before anything is read; the GET check answers
   only `SELLER_IG_VERIFY_TOKEN`. Both webhook addresses exist only on the seller's API front (`agentco/apps/api/urls.py`).
2. Every customer line is first written to the company's database journal (the Inbox, front `seller:desk`) — only
   then is Telegram's offset moved or Meta's webhook answered (see Load) — and every line is kept in `seller_messages`
   (the customer, the AI seller, staff from the page, staff by hand in the Instagram app), once per channel message
   id. Quick messages are answered together after `SELLER_REPLY_DELAY` seconds (3). A voice message is heard when
   voice is on for the seller (`CompanyAPI.hear`, docs/voice.md).
3. The seller is asked through **CompanyAPI on the seller's API front** (`anonymous=True`): a customer reaches the seller
   alone (the front's reach), and every rule of the engine holds: people's details masked before the model, the answer
   checked against the seller's sources (decisions/014), the daily budget. Each customer has their own conversation, so
   the seller sees what was said before (`CompanyAPI.ask(…, memory=)`: see Memory).
4. The answer is sent, kept, and its Markdown taken off. A failed send is kept with why; the customer still shows as
   waiting.
5. A picture the seller made for the customer (`creative:generate_image`, an image service's file) follows its words:
   a photo on Telegram (the bot and the account) and, in Instagram Direct, by a link — Instagram takes pictures only so:
   the desk keeps the picture in memory for 15 minutes at `https://<the seller front's address>/made/<32 random
   characters>.jpg` (`Desk.public_picture`, the view `webhook.made`: those names only, GET, only on the seller's front)
   and hands Meta that link. The link is never written to the customer; without the front's public address the picture
   is noted on the page, not sent. amoCRM gets none (noted).

**Silent.** The seller does not answer a customer staff took ("I'll take it": up to 30 days, until "Back to the
seller"), one staff answered from the page or by hand in the Instagram app (`SELLER_PAUSE_MINUTES`, 30), nor anyone on a
channel whose AI is switched off. What is written meanwhile is kept for it: once staff give the customer back
("Back to the seller"), the pause runs out or the AI is switched on again, a customer whose last line still has no
answer is answered within seconds (`Desk.wake_waiting`, every 5 s), with what staff and the customer wrote meanwhile —
never left waiting for their next message. An answer
it was writing when staff took the customer is **held**: kept, not sent. **Test mode** (`SELLER_LIVE=false`): only
`SELLER_TESTERS` (comma-separated: Telegram ids, Instagram-scoped ids or @usernames, e.g. `7,@begzodasidev`) get
answers; on Telegram the others are not answered, on Instagram their answers are kept, not sent. Test mode and the
testers are switched on the page (Marketing → Messages → **Channels and testing**: test mode at the bottom, then
Telegram or Instagram and an id or a @username, as many as needed): kept in `seller_settings` and `seller_testers`
(seller 0010), they win over `.env` once switched there, and the desk reads them every 3 seconds (`Desk.testing`).
Comments under a brand's posts are kept for the page; the seller does not answer them.

**A brand the seller does not answer.** Marketing → Connections → Brands → the brand → **AI seller** off writes
`"seller_ai": false` into its `META_BRANDS` entry: the AI seller writes nothing to customers who wrote to that brand —
its Instagram Direct, and its amoCRM chats — their lines kept for staff on the page (as when a channel's AI is off) and
never woken by `wake_waiting` (`left_waiting(quiet=…)`); switched on again, a customer still unanswered is answered as
after any silence. Every other brand is answered as before, and the seller is told which brand (`where`: "brand:
Aurora"). An amoCRM chat's brand is its **source**: amoCRM gives each connected Instagram account a source of its own,
so a brand's `amo_sources` (typed on the same dialog, or a link to one of its leads, read once for its source) name its
chats; the desk reads a chat's source once per customer, off the webhook (`channels.amo_source`: its talk's
`source_id`, else its lead's; GET only), and only while some brand names its sources. Telegram's one bot knows no
brand. `channels.brand_rules`, `quiet_brands`, `amo_brand`; `Desk.brand_of`, `brand_quiet`; tests/test_seller_brands.py.

**The seller's tools** (package `seller-desk`, granted to `marketing.seller`): `save_order`, `save_lead`,
`handoff_to_manager` (once per matter: an open one is returned as `already`; `new_matter: true` for another),
`note_demand`, `look_at_post` and `look_at_picture`. The saving ones work only in a customer's conversation (the desk
tells them whose); asked anywhere else (the board, a staff member asking the seller) they save nothing and say so.

**A link the customer sends.** `look_at_post` finds one of our posts by its instagram.com link or media id among the
kept ones (the Marketing pages' `marketing_posts`, 30 days) and gives its caption, type and date; a reel or post
shared in Direct keeps its caption (Meta's `title`) and its link or media id in the line. The seller looks at a link of
ours at once, even before a question, and answers from the caption when it says enough; when the caption does not name
the product(s) it watches the video (`video:watch_video`) and reads them off what it shows; one product → a short line
about it, several → their names and "which one?"; it names what it saw so the conversation keeps it. A link it cannot
find gets a question about the product, not a video.

**A picture the customer sends** is described in words first when the company has `OPENROUTER_API_KEY` (the key of
its voice messages: Gemini through OpenRouter, `channels.see_picture`, the picture sent for that only): its line is
`[rasm: «what it shows»]`, which the seller reads and the page folds under **Details**; without the key, or when that
fails, it reaches the seller as `[rasm]`; the desk keeps the
picture's link or file id (the customer's last 4, in memory, never the picture) and the seller looks at it with
`seller-desk:look_at_picture` (fetched then, shown to the model as a tool's pictures — the engine's `_images`,
docs/marketing.md → Pictures reach the model —, never kept), then answers about the product or problem it shows.

**How it talks to a customer** (CUSTOMER_RULES, in every customer's conversation; the guide still decides what is true
and allowed): the first sentence answers the question, no opening thanks, a greeting only in the first message; short
by default — one sentence, about 120 characters, two at most, and nothing they did not ask (no second product, shades,
SPF, how to use it, the address, no "if you want…") — and at most 3 short lines (about 300 characters) only when the
customer asks for a product's details or for more; options only when asked (at most 3 names, a few words each);
unrelated questions sent together may get a message each (a line of `---` between them, see Load); skin or hair
trouble gets the one product the guide's files make for it (two only when they clearly differ) (pregnancy, a child, an
allergy or an illness go to a manager); the guide's standing notes (working hours, who the company sells to, the
details to leave) at most once a conversation and only when they matter; an angry customer gets one apology and the
handoff. Measured on 105 questions: the median answer went from 310 to 254 characters, opening thanks from 46% to 2%,
the working-hours note from 85% to 45%, and product suggestions for skin and hair trouble appeared where there were
none.

## The page (Marketing → Messages)

Two tabs (the owner took away Status on 2026-11-17 and Demand on 2026-11-21; what customers asked for that is not
sold stays in a customer's card and in `GET /api/seller/demand`):

| Tab | What is on it |
|---|---|
| Conversations | The list (search: name, @account, phone, words; Telegram / Instagram / amoCRM; filters: waiting, with staff, hot, needs a manager, order / lead), the conversation (the seller's and staff's lines, those not sent and why, a customer's photo, voice or video fetched through the channel, the seller's actions between them), the customer's card (where they came from, phone, who answers now, Instagram's 24-hour window, interest cold → hot, the sales stage, their orders, leads and handoffs) |
| Orders | What the seller saved: orders, leads, handoffs, as a sheet (the shared `ListTable`): coloured as Excel (grid lines, grey header and row numbers, the picked cell framed green), a row each, sorted by any column, found by any words, a cell copied with a press, the sheet taken as an Excel file (`POST /api/lists/xlsx`, `seller.view`: `agentco/apps/pages/views/lists.py`). The leads are one list (the owner, 2026-11-21: no sheet per source, no help line above it), every lead whatever it came from: a chat's (its channel, @username, what they want and asked, the sum, the links to the chat and the Google Sheet row), and when every lead listed came from an ad, the ads' columns instead: Meta's lead forms (the form, campaign and ad, then each question of the form a column of its own) and everyone who opened a chat from an ad (a lead from their first line: `LEAD_FOR_AD` makes one lead with no phone yet, dated when they came and with their ad as its source, when `set_source_once` or amoCRM's `set_ad_source` finds the ad, and the desk at each start for those of the last 48 h who have none; the seller's `save_lead` fills that lead in, `fill_ad_lead`, never a second). The ad column shows every ad by its id («#120…»; a lead form's source ends «· #<id>», `forms.source_of`; a brand read before that is read once BACK_DAYS back, `mark_id`; the ad's name on hover), a press away from the ad; the campaign column its campaign (the lead-form beat gives a chat's lead its ad's link, name and campaign through the `ads` contract's `ad_links`, each brand's from its own ad account, `forms.link_chats`; the source is then «ad:<id> · <ad's name> · <campaign>»). A lead counts as one the seller saved, in Analytics and `lead_stats`, only with a phone. New → in progress → done / cancelled is changed in the row, with who and when; one brand at a time: every brand, each of META_BRANDS with how many, and «brand not known», the choice kept in the browser. A customer's brand is the account they wrote to (Instagram, a lead form), else for amoCRM the brand whose account their chat came through (`seller_customers.amo_brand`, seller 0006: found from the chat's source as it writes, and for the customers from before by the desk's `seller-brands` thread at each start, from their lead's source, a few a second; `brand` stays "" for amoCRM, it is part of the customer's key) |

A line's notes are shown as the page reads best (the owner, 2026-11-21): a bare `[rasm]` or `[ovozli xabar]` is left
out when the picture or the voice itself is shown above it, and what the desk heard or saw (`[ovozli xabar: «…»]`,
`[rasm: «…»]`) is folded under **Details**, on every channel. A voice message is played as MP3 (`audio.to_mp3` on the
server: Telegram's Opus in OGG and Instagram's AAC typed `video/mp4` do not play in every browser), brought to one
loudness (`loud=True`: EBU R128 −16 LUFS, so a voice note recorded far from the phone is heard); without ffmpeg the
original is sent. The page takes the frame's whole width.

**Pictures from staff** (the owner, 2026-11-21): a picture pasted into the answer box (Ctrl+V), dropped on it or chosen
with its picture button waits above the box (removable) and goes with **Send**, before the words, each its own message
(`POST /api/seller/conversations/<id>/picture`, the JPEG or PNG as the body, at most 8 MB, `seller.answer`; the page turns
any other picture the browser reads into a JPEG first). The server keeps it in the company's folder
(`seller-pictures/`, `agentco/apps/seller/pictures.py`: 32 random characters, mode 600, 90 days), sends it as a photo
on Telegram (the bot or the account) and in Instagram Direct by the seller front's `/made/<name>` link (served from that
folder for 15 minutes), stops the seller for the customer as a staff answer does, and the conversation shows it.

The desk's own words (the greeting at /start, "a new conversation", the evening question) are in the company's language
(company.yaml `language`), never in the language of the customer's Telegram app (the owner, 2026-11-21: an Uzbek
customer whose Telegram is in English was greeted in English); the seller's answers follow what the customer writes.

**Meta's echo.** Instagram sends back every message the account sent, with another id than the send call gave (on
Instagram with Facebook login); the desk knows its own (the seller's and staff's from the page) by their words to that
customer within the last 2 minutes (`SellerMessageManager.sent_like`), so its own answer never quiets the seller as
"staff typing in the app" and never shows twice.

The channels' state and the AI switch per channel are in the API (`GET /api/seller/status`, `POST /api/seller/ai
{channel: tg|ig|amo|all, on}`, `seller.manage`); the page's top right has only the «Kanallar va sinov» button
(the owner, 2026-11-21): each channel's AI switch, test mode and testers are in its panel. Switching test mode
on switches every channel's AI off and locks the switches until it is off again; a tester is answered all the
same (`Desk.channel_off`). Lines written by hand from the company's Telegram account show as «Xodim (Telegram
ilovasidan)»; the bridge never hands over a chat with a bot (pressing Start in a bot from the account). A voice
message, picture, sticker or file sent by hand from the account comes with its file (the bridge's `media`, the desk's
`STAFF_NOTES`), played or shown on the page; an animated sticker is fetched as its picture (the bridge's /file gives
its thumbnail). The panel's «Javob berishdan oldin kutish» (seller_settings `reply_delay`, seller 0013, 3–120 s; .env's
SELLER_REPLY_DELAY until set; `POST /api/seller/reply-delay`, audited `seller.reply_delay`) is how long the desk waits
after a customer's last message before answering them all: what they write while the seller writes is answered with
it in ONE message (DRAFT_NOTE; `---` only for clearly unrelated questions). An Instagram customer's name and @username
are read when they first write, the AI on or off, and those of the last 30 days without one at each start.

Permissions (docs/web-access.md): `seller.view` reads, `seller.answer` answers, takes and gives back, marks the stage and
moves orders, `seller.manage` switches the AI and connects the seller's bot. The owner has them all; the admin role is
given them by `seller.0001`; an account limited to the `marketing` department keeps them. Every change is audited
(`seller.sent`, `seller.taken`, `seller.released`, `seller.stage`, `seller.order_status`, `seller.ai_on/off`,
`seller.test_on/off`, `seller.tester_added/removed`, `seller.picture_sent`,
`seller.bot_token`, `seller.bot_removed`) with ids, never what anyone wrote. Keys never reach the page; a customer's
photo or voice is fetched by the server.

## Load

The seller answers many customers at once and never freezes on one:

- **Workers.** `SELLER_WORKERS` customers are answered at the same time (default: the seller front's `concurrency` in
  company.yaml, else 16 on the API key and 4 on the Claude subscription; at most 64). One customer's lines go in
  order to one worker at a time; a customer who writes again while being answered is answered next by that same
  worker, so no worker ever waits for another customer. When every worker is busy the log says so once a minute.
  While the seller writes, a Telegram customer sees "typing…".
- **Written again meanwhile.** When the customer writes while the seller is still writing, the answer it wrote is not
  sent: it goes back to the seller with the new lines (`DRAFT_NOTE` in the desk), and the seller writes ONE short
  message that answers all of it; only clearly unrelated questions that one message would make long get their own short
  message each (it puts a line of only `---` between them; at most 3 messages, `parts`). At most 2 answers in a row wait so (`HOLD_MAX`): a
  customer who keeps writing still gets one. An answer with a hand-over always goes, and one waiting when staff take
  the customer is dropped with their lines. A waiting answer lives in memory: after a restart the seller answers the
  new lines with the conversation as it is.
- **Nothing lost.** A line is journaled before Telegram's offset moves or Meta's webhook gets its 200. While the
  database cannot keep it (down, restarting), Telegram's offset stays and the webhook answers 500, so both send it
  again; a repeated delivery is answered once. A line the data itself is refused for is logged and passed, never
  retried for ever. After a restart, lines never started are answered; lines that were being answered when the
  runtime stopped are not answered twice (the seller may already have saved the order): the customer is told a
  manager will answer, and the page shows them waiting.
- **Why not Celery and Redis.** The time goes into the model's answer (seconds on the API key, up to a minute or two on
  the subscription); a queue in another system does not make it shorter. The journal in PostgreSQL gives what a
  broker would — kept through restarts, answered once, many at once, each customer in order — with no second
  database to install, back up and watch on every server (and none on the client's data server in a two-server
  install). The company's bots use the same journal. A broker would earn its place only if several servers answered
  for one company, which the platform does not do (one company per server).
- Measured once (the desk and the engine as they run, a model that takes 1 s an answer; tests/test_seller_workers.py
  keeps the same with 10 customers): 100 customers writing at once are all answered in about 11 s with 16 workers,
  32 s with 4; 300 lines journaled, none lost, never two answers for one customer at once. The database pool
  (`DATABASE_POOL_MAX`, 10) is shared by the whole runtime and was not the limit.

## Memory

Each customer is one conversation with the seller (per channel account), and the seller sees its recent lines as real
turns, so it answers from what was said: what the customer asked for, the order, the address. How much: up to
`SELLER_MEMORY_TOKENS` (15 000) tokens of them, `SELLER_MEMORY_MESSAGES` (60) messages, from the last
`SELLER_MEMORY_DAYS` (30) days (an average shop conversation fits, a customer back within a month is remembered).
Tokens are counted as 3 characters each (`conversations.CHARS_PER_TOKEN`, `Conversations.limits`). The window grows to
that, then jumps to the newest half at once, so the model's prompt cache keeps it (docs/conversations.md → What an
agent sees); the company's own `conversations:` settings stay for its other bots.

**/new** (in the seller's Telegram bot, also its menu, or typed in Instagram Direct) starts a new conversation: the
seller answers "A new conversation has started" in the company's language (like the greeting: the desk's own words
are never in the language of the customer's Telegram app) and no longer goes by the old lines; they
stay on the Messages page and in the database. A customer away for more than 30 days starts fresh by themselves.

## amoCRM's chats

Customers who write to the company in a chat amoCRM connects (WhatsApp, Telegram, Instagram… in amoCRM's imBox) reach
the seller through amoCRM's **account webhook** and are answered through a **contact field and a Salesbot**: amoCRM's REST
API v4 has no "send to a chat", so the answer is written where a Salesbot can read it and the bot sends it. (amoCRM's
other documented way, a widget step's `widget_request`, needs a private integration with a JS widget, whose developer
form asks the company's tax number.)

1. **Receiving.** amoCRM → amoMarket → **+ WEB HOOKS**: event "incoming message" (`add_message`), address
   `https://<the seller front's address>/webhook/amocrm?key=<AMOCRM_HOOK_KEY>`. amoCRM signs nothing, so the address
   carries the company's own key (32+ random characters) and the form's `account[subdomain]` must be AMOCRM_URL's. Each
   message (`message[add][N][…]`: id, text, contact, the lead it belongs to, origin) is kept in the Inbox journal before
   the 200, once; the customer is the amoCRM contact (else the lead), its source `amo:<messenger>`.
   **The company's own accounts are never answered** (two of the company's own Instagram accounts writing to each
   other would otherwise have the seller answer both sides in a loop): a customer whose name or @username is one of the
   brands' own (`channels.own_names`, read from Instagram hourly), and a line that is the seller's own answer of the
   last 2 hours coming back (40+ characters), get no answer. **A comment under a post or an ad is never answered**: it
   is kept on the page as a comment for staff (kind `comment`); the seller answers Direct messages only.
   **A story that tags the brand is never answered**: amoCRM's «Mentioned you in their story» (and Instagram's own
   `story_mention`) is kept on the page, the model is not asked (`desk.MENTION`); only what else the customer wrote is
   answered.
   **A partner is told once**: someone who offers a partnership, sends their own reel or story about our product or
   says they made an ad for us gets the guide's partnership message once and never a name, phone or lead; a lead saved
   before the seller knew is cancelled by `seller-desk:not_a_customer` (status cancelled, «Sotuvchi (AI): …»); a partner
   already joined or waiting gets the guide's one line, then the seller answers `NONE`, which the desk never sends (nor
   its fallback). No emoji habit: the rules say none, at most one in a conversation with a closing thank-you.
   A line is a comment when its own chat's amoCRM source (the talk's; a lead's may be another chat's or none) is the
   account's comments: Unsorted names those `instagram_business_comments:<ig id>` (`channels.amo_comments`, learned
   with the Direct ones; a source counts as comments only while no lead of it was seen as Direct, so one odd entry
   never silences Direct). A post, reel or story shared in Direct comes from amoCRM as Instagram's «The message could
   not be displayed due to API restrictions»: Instagram gives no program what it is (amoCRM neither; Meta's
   Conversations API shows it empty too).
   **A chat opened from an ad starts with that ad's post**: when the line's lead came from an ad (its Meta Ads fields,
   `channels.amo_lead_ad`) and the line came within `desk.AD_CARD_SECONDS` (180) of the lead being made
   (`channels.amo_lead_created`), it is that ad's post: the seller reads «[reklamadagi post ulashildi: matni: «…»;
   <link>; media id: <id>; reklama #<id>: <name> · <campaign>]» (`Desk.ad_share`; the ad's link, name, campaign, own
   text and Instagram media from `ads:ad_links` for the brand, never a demo answer; the caption from our kept posts,
   else the ad's own text) and answers about the product as for a shared reel, watching the video by its media id
   when the words do not name the product (an ad-only post is in no list of the account's posts, so its link alone
   is not found). Any other such line (a share later in the chat, a chat not from an ad) stays as amoCRM wrote it, and
   the seller asks which product, once (the guide).
2. **Answering.** With `AMOCRM_TOKEN`: the answer is written into the contact's text area field `AMOCRM_ANSWER_FIELD`
   (`PATCH /api/v4/contacts/<id>`), then the Salesbot `AMOCRM_ANSWER_BOT` is run on the contact (`POST /api/v4/bots/run`,
   entity type `contacts`); that bot has one Message step to the main contact whose text is `{{contact.cf.<field id>}}`,
   so it goes to the chat the customer wrote in. The lead is never written: writing to a lead still in Unsorted makes
   amoCRM accept it and give it to the token's owner. An answer counts as sent only when amoCRM then shows a message
   sent to the contact's chat (its events `outgoing_chat_message` on the contact or on its lead — amoCRM files it under
   either — read after the gap and once more after `AMOCRM_SENT_WAIT` seconds, 6): else the page keeps it as not
   delivered («amoCRM rad etdi: Salesbot xabarni chatga yubormadi») and the customer waiting. One customer's answers go
   in order, `AMOCRM_BOT_GAP` seconds (4) apart, so the bot reads each before the next is written.
3. **Silent until switched on.** The seller does not answer in amoCRM until staff switch it on (`POST /api/seller/ai
   {channel: amo, on: true}`, `seller.manage`), so the seller's guide can be completed first. Meanwhile every line is
   kept and staff answer in amoCRM.
4. **Staff** answer amoCRM's customers in amoCRM's own chat: the page shows the conversation, not an answer box; «I'll
   take it» keeps the seller silent. A customer given back is answered with their next message. `/new` starts a new
   conversation, as elsewhere.
5. **The seller's own bot in amoCRM.** The seller's Telegram bot may itself be given to amoCRM (Leads → Pipeline
   settings → Add source → Telegram, its token): amoCRM then puts its webhook on the bot, the bot's customers come in
   through amoCRM's chats and so through this channel, and the desk stops polling the bot (taking it back would cut
   amoCRM off; it looks again every 10 minutes and polls again once the webhook is gone). The pages show the bot as
   "connected to amoCRM" (`tg_in_amocrm`). Its customers then get the AI's answers only while amoCRM's AI is on.
6. **Voice messages and pictures.** A line whose attachment (`attachment[type]`, `attachment[link]`) is a voice message
   or audio is fetched from amoCRM's own host (`channels.amo_download`: without the token first, with it only when
   amoCRM refuses, never from another host), heard by the company's speech system (`CompanyAPI.hear`, docs/voice.md)
   and given to the seller as `[ovozli xabar: «…»]`; the seller answers in writing, never by voice. A picture is looked
   at with `look_at_picture` (above); a video, file or sticker is a note (`[video]`…) the seller can answer to.
7. **The lead's stage.** As the conversation goes the desk moves the customer's lead forward in amoCRM's pipeline
   (`channels.amo_move_lead`): only to the stages the company gave an id, only forward in the lead's own pipeline,
   never out of won (142) or lost (143), never back from where staff put it; a lead still in Unsorted is accepted by
   the first move. `AMOCRM_STAGE_ACCEPTED` — the customer left a phone (seen in their line, or a lead, order or handoff
   saved with one); `AMOCRM_STAGE_INFORMED` — the seller told them about a product; `AMOCRM_STAGE_NEED` — their need is
   known. The last two are the seller's own call (`seller-desk:crm_stage`, told only in an amoCRM chat). The seller works
   a lead only up to «need»: `AMOCRM_STAGE_THINKING`, prices (`AMOCRM_STAGE_OFFER`), payment, delivery, won and lost
   are staff's. Each move is in the runtime log with the lead's id and the stage, never what anyone wrote; a failure
   never holds up an answer.
8. **The phone goes to a manager at once.** In an amoCRM chat the phone is the seller's aim (`AMO_RULES` in the
   seller-desk package): early it asks for the name and phone («Ismingiz va raqamingiz?»). The moment they give a
   phone, `seller-desk:save_lead` keeps it («accepted», the contact card) and hands them over itself: a handoff
   «Telefon: …» with the task «AI sotuvchi: mijoz telefon qoldirdi, qo'ng'iroq qiling — …» (`seller_task_lead`) to the
   manager whose turn it is (as below), the customer taken by that manager, and the seller's last message: thanks and
   «Sizga chat orqali ma'lumot bersak qulaymi yoki telefon orqali?» («Вам удобнее получить информацию в чате или по
   телефону?» to a Russian customer; `ASK_HOW`, `closing`), whose answer is the manager's; then the seller stops.
   That line is made in code and sent word for word (`closing_lines`, 2026-11-22: a thanks in Latin with the name in
   Cyrillic, and one with the customer's whole Instagram profile name, had gone out): the customer's own lines decide
   Latin or Cyrillic (a link, «[rasm]» and Instagram's «could not be displayed» never count; Cyrillic with no clear
   Uzbek or Russian gives the model both lines to pick from), and the name is one they wrote themselves, never a
   profile name, in that same alphabet (Малика → Malika to a Latin writer). The
   seller never promises a call on its own: before the phone it asks for it alone, and a question it asked (which one,
   about their need) is never asked again. One question in a message («which one?» first, the phone in the next), the
   phone never asked in two messages in a row, and the last line in the customer's own language. A customer already
   given (a handoff «Telefon:», «Narx:» or «Ish vaqti:» still open) is never given twice. Without a phone the seller
   goes on in the chat: everything they ask about the product («informed»), then exactly what they need («need», the
   third stage) with the phone asked again, then the price.
   **The price.** When they want the price, or ask it at any point, the seller never gives one: `seller-desk:hand_over`
   moves the lead to «need», leaves the manager whose turn it is a task «mijozning ehtiyoji aniqlandi, narx bo'yicha u
   bilan gaplashing — …» (MESSAGES `seller_task_price`, made whether or not `AMOCRM_TASKS` is on) and a handoff «Narx:
   …» on the Messages page, and the seller tells the customer in one line that our manager will talk with them about the
   price. That answer still goes out; from then on the customer is taken («taken by amoCRM: <the manager>», for good
   until staff give them back on the page) and the seller answers no more: what they write is kept for staff. A lead
   staff moved past «need» (or closed) is not answered either (`channels.amo_lead_past`, read before each answer; a
   failure to read lets the seller answer). No hand-over without the customer's phone: `hand_over` refuses until one is
   given or saved, and the seller asks for it in one line; `no_phone` only when they will not give one. A phone goes
   through `save_lead` (above), so `hand_over` is the price question of a customer who will not give one. Except a
   returning customer: amoCRM puts a new chat on the customer's old lead, and a lead won or lost 24 hours ago or more
   (`AMO_RETURN_HOURS`, its `closed_at`) is answered again; the seller never moves it (`amo_move_lead` leaves won and
   lost where they are), and a price question still goes to a manager as a task on that lead. One closed lately stays
   staff's, and a customer the seller handed over stays taken until staff give them back on the page.
9. **A task for a person.** With `AMOCRM_TASKS=on` (off unless said) a new handoff or order in an amoCRM chat leaves an
   amoCRM task «AI sotuvchi: bu mijoz bilan gaplashing — …» (MESSAGES `seller_task_*`, the company's language: the
   matter, phone, name, region), type 1 («Связаться»), due in `AMOCRM_TASK_MINUTES` (60); a lead (a phone left) in an
   amoCRM chat is the hand-over itself (8), its task made whether or not `AMOCRM_TASKS` is on.
   Who gets it: the manager of `AMOCRM_TASK_USERS` this customer already has (one customer, one manager: a customer's
   handoff and price question never go to two managers), else the managers in turn (ids in order: a → b → c → a, the
   one after whoever got the last new customer, kept as `seller_orders.assigned_to`, seller 0004; a customer's later
   tasks never move the turn), else the lead's responsible user, else the contact's.
   On the lead; on the contact while the lead is still in Unsorted (a write would accept it), where amoCRM has nobody
   responsible yet: without `AMOCRM_TASK_USERS` such a task goes to the token's owner. The manager whose turn it is
   also becomes the contact's responsible user and, once out of Unsorted, the deal's (a manager allowed to see only
   her own deals could otherwise open neither the task's deal nor its chat); amoCRM refusing that move never costs the
   task. The task's text starts with «Chat: <the link of the card it is on>», since the task list shows only a text's
   first lines. A matter already passed (an open handoff) makes no second task. Elsewhere (Telegram, Direct) a handoff
   is only on the Messages page.
10. **Working hours.** `SELLER_WORK_HOURS` (`Mon-Sat 09:00-18:00`, the company's clock; days in English or Uzbek,
   `du-sh`; empty = never) is when an operator is at work: then the seller in an amoCRM chat brings the customer to them
   quickly (`WORK_RULES`, added to the rules only then): it asks the name and phone early («Ismingiz va raqamingiz?»; a
   price question gets «Narxini operatorimiz aytadi — raqamingizni qoldirasizmi?»; the answer and one question, two
   short sentences at most), and the phone goes to the operator whose turn it is through `save_lead` (8), ending with
   the chat-or-phone question. Outside those hours the seller works the lead step by step as above, and a manager is
   promised only at the hand-over, with the real time (`AFTER_RULES`, `channels.work_when`: «Dushanba kuni soat 09:00
   da menejerimiz narxlar haqida ma'lumot beradi» on a Saturday evening, «ertaga…», «bugun…»), never a manager to a
   customer nobody was given.
11. **The evening question.** At `SELLER_EVENING` (`22:00`, the company's clock; empty or `off` = never; the desk's
   thread `seller-evening` looks every 30 s and runs once a day, also when the runtime starts after that time) each
   amoCRM customer who wrote that day and went silent after the seller's answer — the seller's, not with staff, AI on,
   their brand not quiet, not asked yet that evening (`SellerCustomerManager.to_nudge`) — gets one short question the
   seller writes from the conversation (`desk.EVENING_NOTE`: one sentence about what they were interested in, no
   greeting, no new product, no price), sent as any answer and kept in the conversation; when nothing is worth asking
   (they said no or goodbye, will come to the shop, a partnership offer, the matter is a manager's, the last message
   asked the same) the seller writes `NONE` and nothing is sent. A customer asked that way who has not written by the
   next evening (asked 20 h before or more, `to_close`) has their lead closed as not sold (`channels.amo_close_lead`:
   status 143 in its own pipeline, never a lead already won or lost) and their card's stage `lost`. The lead each
   customer's chat is on is kept (`seller_customers.lead`, seller 0005, with `nudged_at` and `closed_at`), so a restart
   forgets none.

Setting it up:

1. The seller front on the internet: `./bin/agentco front public seller --domain <domain>`.
2. amoCRM → a contact's card → add field: a «Text area» field `AI javob` on contacts; its id → `AMOCRM_ANSWER_FIELD`.
3. A Salesbot without a trigger: one **Message** step, to Main contact, text `{{contact.cf.<that id>}}`; its id →
   `AMOCRM_ANSWER_BOT`.
4. `AMOCRM_HOOK_KEY` (any 32+ random characters), with the two ids, in Data → Connections → amoCRM or the company's .env;
   `AMOCRM_URL` and `AMOCRM_TOKEN` as the amocrm connector has them. Restart the company.
5. amoMarket → + WEB HOOKS → the address above, event "incoming message".
6. Switch the AI on for amoCRM (`POST /api/seller/ai {channel: amo, on: true}`, `seller.manage`) once the seller's guide
   is ready.
7. The stages (optional): amoCRM → Leads → the pipeline; each stage's id (`GET /api/v4/leads/pipelines`) into
   `AMOCRM_STAGE_ACCEPTED` («Қабул қилинди»), `_INFORMED` («Малумот берилди»), `_NEED` («Эҳтиёж аниқланди») on Data →
   Connections → amoCRM. A stage left empty is never touched; without `_NEED` the seller cannot tell a lead staff took
   further, so it answers there.
8. The managers who take the hand-over in turn: their amoCRM user ids, in order, into `AMOCRM_TASK_USERS`
   (`9000001, 9000002, 9000003`). Empty: the lead's responsible user gets it.
9. Optional, in the company's .env: `SELLER_WORK_HOURS=Mon-Sat 09:00-18:00` (an operator at work: name, phone,
   then the hand-over) and `SELLER_EVENING=22:00` (the evening question, the next evening's close).

Built from amocrm.ru's developer pages and tested against a fake. Check by hand on a new account first: whether a bot
run through the API sends its message to the customer's chat (fill the field on a lead, run the bot from the lead's
card), on a lead still in Unsorted, the webhook form's exact fields on that account, and whether the account's plan
allows webhooks and the bots API. Another Salesbot already running on the lead (amoCRM's own among them) stops ours.

## Lead forms

People who fill a brand's Meta instant form (a lead ad: `ads:create_campaign` with `goal: lead_form`, or a form made by
hand in Ads Manager) come to **Orders → Leads** too, beside the leads the AI seller saves. The runtime's marketing
thread (`agentco/apps/seller/forms.py` `form_tick`, called by `marketing/sync.py` `marketing_tick`) asks the company's
`ads` connector every 5 minutes, brand by brand of META_BRANDS with an ad account (or the company's one account), what
the page's forms received since the last entry it saw (meta-ads `form_leads`: reading only, through the page's token,
which needs `leads_retrieval`); the first read goes 3 days back, so a form's old entries do not arrive as new. Each
entry is kept once (Meta's id is the customer's ref): a customer of channel `form` with the name, its source
`form:<form> · <campaign or organic> · <ad>`, and a lead with the phone, new for staff. It is kept under the brand whose
ad account its ad is in (`form_leads` gives each entry its ad's `ad_account`; `forms.home_of`), whichever brand's read
saw it; an entry without one (no ad, an ad in no brand's account, or one not known) stays under the page's own brand,
or under **no brand** when several brands share that page (the owner, 2026-11-24: a client's five brands on one page
had every entry five times; «brandsiz qolaversin»). The Leads' brand filter always offers «No brand» («Brendsiz») when
the company has brands. The name and phone are found in
whichever field holds them (Meta's own, or a question typed in Uzbek or Russian: «ismingiz», «полное имя», «telefon
raqamingiz», «номер телефона»); every other answer goes into the lead's text with its question, in the form's own
words (the forms are read with their `questions`, so a key and a chosen answer's key read as the question and the
answer people saw, a question without the « ?» at its end so the Leads sheet's column for it stays the one its
earlier entries made; a form Meta gives without them keeps its keys, «_» read as spaces); a second name or phone the
form also took is added as «Formadagi boshqa ism» / «Boshqa telefon» (MESSAGES `form_other_name`, `form_other_phone`).
A form's entry has no chat: the page shows it only among the leads, with the phone to call and no conversation to
open, and an answer typed for it is refused (`form_lead`). Never from a demo connector; nothing is written to Meta; a
brand that fails is named in `marketing_sync` (source `lead_forms`) and asked again in 5 minutes. `form_leads` is in
the `ads` contract (optional) and given to no agent: people's names and phones stay on the page.

Each lead keeps its ad's link (`seller_orders.link`, seller 0007): `form_leads` reads each entry's `ad_id` and gives
`ad_link`, the ad as people saw it: its Instagram post (the creative's `instagram_permalink_url`) when it was made from
one, else Meta's shareable preview of the ad (`preview_shareable_link`, opened without Ads Manager). Read with the
system user's token, 50 ads a call (one by one when Meta refuses a call), once an ad for the process; only an https
address is kept; a lead whose ad cannot be read, or an organic one, has none, and nothing about a link ever stops the
leads. On the Leads sheet the **Ad** cell is then a link that opens it in a new tab (a press elsewhere still copies the
cell). A brand read before the links were kept (its `marketing_sync` counts without it in `linked`) is read once 30
days back (`forms.BACK_DAYS`): its kept leads get their link (`forms.link`, never written over one), and an entry older
than its last read is never added as new.

## The Telegram account

Besides the seller's bot, customers may write to the company's own Telegram **account** (an ordinary account, a phone
number). `services/telegram-account` signs in to it (Telethon) and makes it a channel of the desk, `tga`, next to `tg`
(the bot): every private message a customer sends it is handed to `https://<seller front>/webhook/telegram-account`
(`agentco/apps/seller/webhook.py`, JSON in the Bot API's shape, behind the shared `TELEGRAM_ACCOUNT_SECRET`), kept in the
journal and answered like the bot's; what the desk says (the seller's words, staff's answers from the page, the
seller's pictures, "typing…") goes out through the bridge's door on 127.0.0.1 (`TELEGRAM_ACCOUNT_URL`, default
`http://127.0.0.1:8395`, never another machine). A file a customer sent is named `<chat>:<message id>` and fetched from
the bridge only when the seller or the page needs it. Someone writing from the account by hand (the owner's phone)
quiets the seller for that customer like staff in the Instagram app; the desk's own messages never do. A message stays
unread in the account until the desk answered there, so what the seller leaves is unread for a person.

The account's AI switch **starts off** (`SILENT_UNTIL_ON`): it is a person's own account, so every private chat would be
answered. Each channel's switch is its chip at the top of Marketing → Messages (Telegram bot, Telegram account,
Instagram, amoCRM): a press stops the AI seller there (asked first) or starts it again (`seller.manage`). Conversations
show which way the customer wrote (the bot or the account); staff answer either from the page. Tests:
`tests/test_seller_account.py`, `services/telegram-account/test_bridge.py`.

Setting it up: `TELEGRAM_ACCOUNT_SECRET` (any long random value) in the company's `.env` and the bridge's, the bridge
with `TG_DESK_URL` (services/telegram-account/README.md), then switch the account on in the page.

## Leads in a chat, the Google Sheet and the managers' message

In a Telegram or Instagram chat a customer who wants to buy ("olmoqchiman", a choice, a price agreed) is a lead **at
once** (`seller-desk:save_lead` without a phone: the chat is how to reach them), with what they want, what they asked
(`asked`) and the sum worked out with them (`amount`, so'm); when they give a phone or a name later, the same lead is
filled in. An amoCRM chat's lead still needs the phone. The Leads sheet shows each chat lead's username (a link to the
chat in the manager's own Telegram or Instagram), what they asked, the sum, and its Google Sheet row.

Not only answers (the owner, 2026-11-21: «olaman degan odamni nomerini so'raysan … beramasa ham … lidlar qatoriga
qo'shasan»): "olaman", "sotib olaman", "беру", "куплю" are wanting to buy too, and a customer who will not give a phone
stays a lead (asked once, not again after a refusal). **A phone the customer writes is always on a lead**, in code, not
only in the seller's words (`Desk.phone_lead`, after every batch of a Telegram, account or Instagram chat, the AI on
or off, staff answering, test mode): an Uzbek number (+998, the operator's two digits, 3-2-2) or any +country one
(`PHONE_FOUND`; a sum such as «1 500 000 so'm» never is one), unless a lead of theirs already has it, goes through the
package's `save_lead`: their open lead gets the phone, else a new lead is saved with their words. What a picture shows
(`[rasm: «…»]`) is never taken for their phone; a voice message's words are.

Each new lead, in the background (a customer's answer never waits for it):
- **the company's Google Sheet** — the package's `sheet: {spreadsheet, tab}` (company.yaml `packages: seller-desk:`;
  the spreadsheet by id, address or name, the tab `lidlar` by default) and the service account's JSON key in `.env` as
  `GOOGLE_SHEETS_KEY` (the JSON, or its base64). Google's official Sheets API with the service account (signed here,
  RS256); the spreadsheet must be shared with the account's e-mail (Editor). The first row gets the columns' names when
  the tab is empty (Sana, Kanal, Username, Ism familiya, Telefon, Nima olmoqchi, Nima so'radi, Summa, Chat, Lid #);
  each lead is one appended row, and its address is kept on the lead. A failure is audited (`lead_sheet_failed`) and
  the lead stays; a lead the sheet missed (saved before the Google key was added, or when Google failed) is copied by
  the package's minute job `leads_to_sheet` (the last 14 days, oldest first, once; told once an hour while it fails).
  The key may also be the Google key saved on **Connections** for the spreadsheet system
  (`GOOGLE_SERVICE_ACCOUNT_JSON`), read when `GOOGLE_SHEETS_KEY` is not set.
- **the managers' message** through the company's bot, to the account chosen on the Leads tab (below), else to the
  package's `notify` (`owner` by default, an approved group's chat id, or a person's Telegram id who opened the bot):
  "🆕 Yangi lid", the customer's name and @username (Telegram makes it a link), the channel, the phone, what they want
  and asked, the sum, and links to the Google Sheet row, the chat and the page. Tests: `tests/test_seller_leads.py`.

**Sign designs** (the owner, 2026-11-21; package config `designs: {enabled: true}`, a `creative` image system:
openrouter-images — ChatGPT's pictures through OpenRouter on the company's one OpenRouter key, about $0.04 a picture —
or openai-images): a customer who wants a sign is asked, in one line, for the brand name (the sign's exact text) if not
given yet and for a photo of the place («Joy (fasad) rasmini tashlang — shunga mos qilib dizayn tayyorlab
yuboraman»; optional — in code: `make_designs` without the photo refuses until a seller's line asked for it
(`ASKED_PHOTO`) or the customer said they have none (`NO_PHOTO`), telling the seller to ask). Then
`seller-desk:make_designs(text, details, use_photo)` makes four designs at once in four
styles (`DESIGN_STYLES`, or the config's `styles: [{en, uz}]`) through `app.spend("creative", "generate_image", …)`
— the seller's own rules, all four within what is left of today's budget, each cost counted — drawn over their photo
when `use_photo` (the photo kept with `media.keep_file`; openai-images then uses `/images/edits`, and only with files
the platform kept, never a link or another path), puts them together as ONE JPEG numbered 1–4 (`collage.py`, ffmpeg)
and sends it after the seller's words (`app.attach`); the variants and the collage are kept in the company's
`seller-pictures/` folder and in `seller_designs` (seller 0012: the text, the variants, the one chosen). In demo mode
nothing is sent to the customer. When they name the one they like, `seller-desk:design_chosen(number, phone…)` notes it
and saves (or fills in) their lead «Vyveska «TEXT» — N-dizayn yoqdi», and the seller says the operator will contact
them (and asks once for the phone). The managers' account then gets a **card**: the liked design's picture with the
lead under it («🆕 Yangi lid», or «🎨 Lid #N: dizayn tanlandi» for a lead saved before); none liked: what to change,
then new designs (three rounds at most). Tests: `tests/test_seller_designs.py`.

**Who is told of new leads** (the owner, 2026-11-21): the Leads tab's bar names the account («Yangi lid xabarlari:
@… · @coo_…_bot orqali»); `seller.manage` changes it (`POST /api/seller/lead-notify/set {who}`: a Telegram id, or a
@username someone wrote to the company with — found in the bots' contacts and the seller's Telegram chats,
`SellerCustomerManager.telegram_id_of`) and sends a test (`…/test`). The main bot (`TELEGRAM_BOT_TOKEN`) greets the
account when it is chosen (`MESSAGES["seller_notify_hello"]`); one that never opened the bot (the company's own account) is
kept all the same, the page saying to press Start in the bot (until then each lead goes to the owner). Kept in `seller_settings` `lead_notify` (seller 0011: `value` "<id> <label>"), read at each
lead by the desk's `tell_lead_watcher` (the package's door); it failing, the package's own `notify` is told
(`lead_notify_failed` audited). "" goes back to the owner. Audited `seller.lead_notify`.

**Every message in the Google Sheet** (the owner, 2026-11-21): with the package's `sheet: messages_tab` (a tab of the
same spreadsheet, e.g. `xabarlar`), every line of every channel — the customer's, the seller's, staff's from the page
or the app, held or not sent too — becomes a row each minute (the package's `messages_to_sheet` schedule, up to 500 a
minute, oldest first): Sana, Kanal (Telegram bot / Telegram akkaunt / Instagram / amoCRM), Brend, Mijoz, Username, Kim
yozdi (Mijoz / AI sotuvchi / Xodim (who) / Xodim (ilovadan)), Xabar (a comment marked `[komment]`), Holat (keldi /
yuborildi / yuborilmadi: why), Chat, Mijoz #, Xabar #. The last line copied is kept in the package's
`seller_desk_exports` only after Google took the rows, so a failure is tried again the next minute and nothing is
copied twice; the failure is audited `messages_sheet_failed` once an hour while it lasts. What people wrote goes to the
company's own spreadsheet this way: switch it on only when the company wants that (empty `messages_tab` = off).

## Setting it up

```yaml
# company.yaml
packages: {seller-guide: true, seller-desk: true}
departments: {marketing: {enabled: true, agents: {seller: true}}}
# optional: the leads and every message also in the company's Google Sheet
# packages:
#   seller-desk:
#     config: {sheet: {spreadsheet: faza_marketing, tab: lidlar, messages_tab: xabarlar}}
```

```bash
./bin/agentco front add seller --api --entry marketing.seller --reach marketing.seller --label "Seller"   # makes its key
./bin/agentco front public seller --domain seller.client.uz      # Instagram and amoCRM: they must reach the webhooks
```

The seller's bot: **Marketing → Connections** on the web pages (`seller.manage`): paste the token @BotFather gave,
"Check and save" — it is checked with Telegram and saved in the company's .env, and the company restarts. The brands'
Instagram accounts are added on the same page under **Brands** (docs/marketing.md → Several brands), and
`META_APP_SECRET` / `SELLER_IG_VERIFY_TOKEN` are typed on the Instagram card on Data → Connections (Connect / Change
keys, `settings.manage`). Or by hand:
`.env` (the company's, never a repository): `SELLER_BOT_TOKEN` (a new bot from @BotFather, only for customers),
`META_APP_SECRET` and `SELLER_IG_VERIFY_TOKEN` for Instagram, with the brands' accounts as the Marketing pages read them
(`META_BRANDS` with each brand's `ig_user_id`, `ig_token` and `page_id`, or `META_IG_USER_ID` + `META_SYSTEM_USER_TOKEN`
+ `META_PAGE_ID`); optional `SELLER_LIVE`, `SELLER_TESTERS`, `SELLER_REPLY_DELAY`, `SELLER_PAUSE_MINUTES`,
`SELLER_WORKERS` (see Load), `SELLER_MEMORY_TOKENS`, `SELLER_MEMORY_MESSAGES`, `SELLER_MEMORY_DAYS` (see Memory),
`SELLER_FRONT` (default `seller`). A Telegram Bot API server of the company's own may be named in `TELEGRAM_API_URL`
(`agentco/telegram_api.py`); without it the seller's bot talks to Telegram's cloud. In the Meta app: Webhooks →
Instagram, the callback URL `https://<the seller front's address>/webhook/instagram`, the verify token, fields `messages`
and `comments`; the account subscribed to the app; the app Live with `instagram_business_manage_messages`. Restart the
company after a change.

## Not yet

- The seller does not answer comments (they are kept) and does not post orders to a managers' Telegram group.
- Conversations from an earlier panel are not copied: another company's customers never enter this company's database.
- amoCRM: no answer from the page (amoCRM gives no such call).

---

**O'zbekcha qisqacha.** Mijozlar kompaniya sotuvchisiga Telegram (sotuvchining o'z boti), Instagram Direct va amoCRM
chatlarida yozadi; AI sotuvchi (`marketing.seller`, yo'riqnoma bo'yicha) javob beradi; xodimlar hamma yozishmani
**Marketing → Xabarlar** sahifasida ko'radi: shu yerdan javob yozadi, mijozni «O'zim olaman» bilan AI'dan oladi va
«Sotuvchiga qaytarish» bilan qaytaradi, buyurtma, lid va menejerga uzatishlarni bajaradi. Bo'limlar: Suhbatlar,
Buyurtmalar (lidlar Excel ko'rinishida, Excel faylga olish mumkin), Talab. Kanal bo'yicha AI'ni yoqish/to'xtatish:
`/api/seller/ai` (`seller.manage`). Bitta brend uchun AI'ni o'chirish: Marketing → Ulanishlar → Brendlar → brend →
«AI sotuvchi»; shu brendga (uning Instagram Direct'i va amoCRM suhbatlari — amoCRM manbasi bo'yicha) yozganlarga AI
javob yozmaydi, xabarlari xodimlar uchun saqlanadi. Ruxsatlar: `seller.view` (ko'rish), `seller.answer` (javob,
olish/qaytarish, bosqich, buyurtma holati), `seller.manage` (AI o'chirgich, sotuvchi boti). Yuklama: bir vaqtda
`SELLER_WORKERS` ta mijozga javob yoziladi (API kalitda 16, obunada 4); har xabar avval bazadagi jurnalga yoziladi,
shuning uchun qayta ishga tushirishda yoki baza vaqtincha ishlamay qolsa ham yo'qolmaydi va ikki marta javob
berilmaydi; Celery va Redis kerak emas (sabablari yuqorida, «Load»). Xotira: sotuvchi har bir mijoz bilan suhbatining
oxirgi qismini ko'radi — 15 000 tokengacha, 60 xabar, oxirgi 30 kun (`SELLER_MEMORY_*`); mijoz `/new` yozsa yangi suhbat
boshlanadi (eski yozishmalar sahifada qoladi). Sotuvchi botining tokeni **Marketing → Ulanishlar** sahifasida qo'yiladi
(`seller.manage`): Telegram bilan tekshiriladi, `.env` ga saqlanadi va kompaniya qayta ishga tushadi. Ulash: yuqoridagi
`company.yaml`, `agentco front add seller …`, `.env` dagi `SELLER_BOT_TOKEN`, Instagram uchun `META_APP_SECRET`,
`SELLER_IG_VERIFY_TOKEN` va sotuvchi front'ining internet manzili.

**amoCRM chatlari.** amoCRM'ga ulangan har qanday chatda (WhatsApp, Telegram, Instagram…) yozgan mijozning xabari
amoCRM webhooki orqali `/webhook/amocrm?key=<AMOCRM_HOOK_KEY>` ga keladi; javob kontaktning «AI javob» maydoniga
(`AMOCRM_ANSWER_FIELD`) yoziladi va kontaktda Salesbot (`AMOCRM_ANSWER_BOT`, matni `{{contact.cf.<maydon id>}}`) ishga
tushiriladi (lidga tegilmaydi) — u javobni mijoz yozgan chatga yuboradi. **amoCRM'da sotuvchi xodim yoqmaguncha jim
turadi** (`/api/seller/ai`, kanal `amo`): xabarlar saqlanadi, xodimlar amoCRM'ning o'zida javob beradi. Ulash tartibi
yuqorida.
