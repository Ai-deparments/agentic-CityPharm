# The Marketing department

What the owner gets: content ideas and plans for their niche, reels scripts and captions, what people say in the
comments, which posts they love and which they skip, what competitors do, weekly reports, paid ads run by a
targetologist, and a seller who answers customers on Telegram, Instagram Direct and amoCRM's chats — with every post and
every money change approved by a person first.

| Agent | Does | Tools |
|---|---|---|
| Mahsun · CMO | direction, budget, KPIs; hands work out; hands every ads question to the targetologist and relays its answer | web search, account and ad numbers, the ads report, sales, what is planned, the brand page and the account study, `video:watch_video` |
| Zubayr · SMM, brand and creative | content plans, reels scripts, captions, comments, Instagram Direct; concepts, image and video prompts and design direction (the creative studio); the brand's tone, facts (✅ / 🟡 / ❌) and red lines; trends and market news from the internet; makes the post's image or video with Higgsfield; publishing and scheduling | `social:*`, `planner:*`, `creative:*`, `video:*`, `brand_page:*`, web search |
| Hasan · copywriter | the final words: captions, carousels, useful posts, bio; ad texts, offers, landing pages, Direct message sequences | post numbers, comments (without authors), the brand page, web search |
| Zayn · targetologist | Meta ads: campaigns, audiences, budgets; daily check at 18:00; whether a launch can be made (launch_check); posts and stories at a set time; captions from a watched video | `ads:*`, `planner:*`, `video:watch_video`, `social:*` numbers, `brand_page:*`, `crm:lead_fields` |
| Amir · analytics, competitors and customers | numbers → decisions; the weekly report, Monday 09:00; competitors (their best posts and reels, watched) and the local calendar, a weekly digest Monday 10:00; the customer base, deals and loyalty (CRM). No web search, so every number it answers with is checked | `social:*` stats, `social:competitor_posts`, `ads:*` stats, sales, `crm:*`, `video:*`, `brand_page:*` |
| Ammor · video editor and maker (montajor) | from an idea or a photo to a finished video: the photo speaks, in a voice, with subtitles, on Wan 3.0; a product advert from a person's and a product's photos; and clips from a long video (a YouTube link, a file, parts joined into one), in the format of the place they go: subtitles, cards, the brand; an advert with AI videos and music from videos where nobody speaks ([video.md](video.md)); watches reels and plans edits for footage still to be filmed | `video:*`, `creative:*`, publishing, post numbers |
| Anvar · seller | answers customers from the company's seller guide (docs/seller-guide.md) on the seller desk (docs/seller-desk.md) | the `seller-desk` package's tools, `video:watch_video` |

The method comes from Imir, a live marketing agent: ideas pass an 8-question check, content
plans are tables with a hook and a call to action for every post, sales = distribution × visibility × price × demand ×
repeat purchases, campaigns are hypotheses with a KPI and an end date whose lessons are remembered, and posts are ranked
by what people do with them (shares and saves before likes). Nothing company-specific came along: each company's
brands, products, audience and red lines go into its own `knowledge/` documents.

Every marketing agent also has the **playbook** (the `marketing-playbook` package, below): the methods of a working
marketing team, read topic by topic when the work needs it.

## Connectors (official APIs only)

| Capability | Connector | Tools |
|---|---|---|
| `social` | `instagram` (Meta Graph API) or `metricool` (every network of the brand) | `account_stats`, `account_days`, `post_stats`, `stories`, `comments`, `competitor_posts`, `direct_messages`, `account_check`, `publish_readiness`, `direct_readiness`, `publish_post` ✎ — each with `network` |
| `planner` | `metricool` | `channels`, `best_times`, `scheduled_posts`, `schedule_post` ✎, `cancel_post` ✎ |
| `ads` | `meta-ads` | `ad_account`, `campaign_stats`, `ads_report`, `ad_comments`, `readiness`, `launch_check`, `find_targeting`, `ad_links`, `form_leads`, `create_campaign` ✎, `activate_campaign` ✎, `pause_campaign` ✎, `set_daily_budget` ✎ |
| `brand_page` | `marketing-page` (the Marketing pages' own copy, below) | `brand_page`, `account_study` |
| `video` | `video-watch` (frames here; Gemini when keyed; our Instagram media through Meta's API) | `watch_video`, `study_video` (both run without approval and count their cost: see "Watching videos") |
| `crm` | `amocrm` | `list_contacts`, `deals`, `pipelines`, `lead_fields` |

✎ = changes something outside: see "Approvals" below.

- **Comments** reach the agents without their authors: what people want is in the words, not in who wrote them.
- **Competitors** are read through Instagram business discovery (public business and creator accounts). Nothing is
  scraped and no site is logged in to; only their videos may be downloaded with yt-dlp, where the company switched it
  on (Watching videos, below).
- **The agents' tools read when asked**; the Marketing pages read their own copy, kept by the runtime (Marketing pages,
  below).

## Demo mode

The connectors start in `mock` mode: a demo account with a month of posts (one viral behind-the-scenes reel, one weak
post, carousels people save), 20 comments asking about prices, delivery and new branches, and three ad campaigns, one of
them wasting money on a tired audience. Every answer says `"demo": true`, and agents say so. Changes made in the demo
(a published post, a paused campaign) are kept in memory until the company restarts. A demo answer is never kept on the
Marketing pages.

```yaml
connectors:
  social: {use: instagram, mode: mock}      # real = the company's own account
  ads: {use: meta-ads, mode: mock}
```

## Approvals: a person approves the exact change, and approving runs it

A tool marked `write: true` never runs on an agent's word. The engine first asks the tool to check the call without doing
it (`dry_run`): a refusal — over the budget limit, no end date, an account that cannot pay — goes straight back to the
agent and nobody is bothered. Otherwise the exact call is saved with an approval and the approver gets the tool's own
description of it:

```
🟡 Approval needed #14 — Zayn:
Change the daily budget of «Autumn promo» (120211…) from 10.00 USD to 12.00 USD.

Approve: /approve 14 · Reject: /reject 14
```

`/approve 14` runs exactly that call, once, and answers with the result ("✅ Done: «Autumn promo» now spends 12.00 USD a
day."). `/reject 14` drops it. A request older than 72 hours is not run: the agent has to ask again with fresh numbers.
This holds for every connector's write tools, not only Meta's (`Engine.run_approved`).

## Limits in code (meta-ads)

- New campaigns are created **PAUSED**, with an **end date** at most `ADS_MAX_DAYS` (default 90) ahead. With
  `start: true` (the person asked to run it) the one approval of its preview — which says it starts spending at once —
  also switches it on: each object is made paused first and switched on after; a refusal puts back to paused whatever
  was on, and the answer's `start_error` says so.
- No daily budget above `ADS_MAX_DAILY_BUDGET` (default 50, in the ad account's currency), for new campaigns, budget
  changes or switching on.
- Nothing is created or switched on while the ad account cannot pay (unsettled, disabled, in a grace period).
- Only campaigns of the company's own ad account can be changed.
- Switching on, pausing and budgets are each their own approval.
- Every campaign ends: one made in Ads Manager without an end date, or past its end, is switched on (continued) only
  with `end_date`, which the agent asks of the person; it is set on the campaign (its ad sets' `end_time`, and its
  `stop_time` when it has one) before it is switched on.
- Before an ad the targetologist asks, in one message with a proposal beside each, what is still open: brand, goal,
  what it shows, where, age and gender, interests, placements, link, daily budget and end date, the KPI; what the
  person leaves to it takes its proposal; the budget it proposes is a 5–7 day trial from the brand's own cost per
  result (playbook `ads-launch`). Asked to stop an ad, it pauses it at once.
- An ad from a file reads only the company's `ads/`, `videos/`, `media/` or `video/inbox/` folder (by the file's name,
  nothing outside it); a post Meta will not promote (licensed music, stickers, a shopping tag) is refused before anything is made; a
  campaign Meta refuses halfway is deleted, with its creative and lead form, so nothing half-made is left.

### Campaign goals (create_campaign)

Ported from the owner's marketolog team (`plugins/shared/ads`: boost.py, creative.py), kept to the limits above. One
campaign, one ad set, and one ad in it — or several ads in that same ad set, when the call is given several posts or
files (at most 5: `post_id`/`media` as a list, or one line separated by commas). Several ads in one ad set is how two
or three videos are tried against each other: Meta spends the one budget on whichever works, while a campaign each
would split the budget and make Meta learn every one of them from nothing. All for one `goal`:

| `goal` | Meta's objective → optimization | One result is |
|---|---|---|
| `messages` | engagement → conversations, destination Instagram Direct, button "Send message" | a Direct conversation started (the seller desk answers it) |
| `profile_visits` | traffic → profile visits | a visit to the Instagram profile |
| `engagement` | engagement → post engagement | a like, comment, save or share |
| `link_clicks` (default) | traffic → link clicks, `link` required | a click to the link |
| `reach` | awareness → reach | people reached |
| `video_views` | awareness → ThruPlay (a reel or a video file only) | 15 seconds or the whole video watched |
| `lead_form` | leads → a form on the ad (full name, phone, up to 5 questions of its own) | a filled form |

What it shows: our post (`post_id`, Meta checks it can be promoted) or a file (`media` + `text`, optional `headline`): a
"dark" ad, never posted to the profile. A file narrower than 500 px (as shown: a phone video's rotation counts) is
refused before anything is made or approved, in the dry run and in `launch_check` too (`too_narrow`): Meta makes such
an ad, then never shows it on Instagram (a client's bot, 2026-11-26: a 480×854 video, switched on, 0 impressions, error
2875006 «media not wide enough»). It is never enlarged: the agent asks for the original file. With `start`, the ads are
read once right after they are switched on: one Meta keeps off (`WITH_ISSUES`, `DISAPPROVED`) makes the answer
`status: NOT_SHOWN` with `not_shown` (Meta's own words), never «switched on, spending». A picture is uploaded to the ad account; a video in parts (Meta's resumable
upload) with a frame of its first second as its cover, and the ad waits until Meta has processed it (up to 8 minutes;
then the agent asks again and the upload is not repeated). Where: `cities` (+ `radius_km` 17–80), `regions` (viloyat),
`countries`, or a point (`latitude`, `longitude`, the shop) with `radius_km` 1–80. Each city and region is looked up on
Meta (in English, `locale=en_US`) in the dry run already, so the preview names Meta's own place for each («Nukus (Meta:
Nukus, Karakalpakstan)»): a city only as a whole city of that name (Meta's `subcity`, a district or a village, is never
one: Meta refuses it among cities, and its nearest other town is never taken for the name: «Sirdaryo» is refused, not
Gulistan), a name with «viloyat» in `cities` is refused with «give it in regions», and a region is found as written,
without «viloyati», or by its English name (Qoraqalpog'iston → Karakalpakstan); a city inside a region also given
is refused (Meta: «Remove a conflicting location to continue»: the city or the whole region). Before this, an ad set
whose first search hits were villages of the city's name was refused by Meta only after its approval («City targeting
isn't supported in the country you selected»). No age or gender = Meta's Advantage+ audience;
narrowed = Advantage+ off. Placements: Instagram for every goal but link clicks (automatic), or `instagram_and_facebook`;
within them `instagram_positions` and `facebook_positions` choose the placements by hand (Meta's own names: `reels`,
`story`, `stream` = the feed, `explore`, `profile_feed`, `ig_search`; our `stories`, `lenta` and `reel` are accepted
too), and naming any of them is also what decides the platforms. Given none, Meta places the ad as it always did; given
`["reels", "story"]`, the feed is left out — on the two accounts measured, a result there cost about twice as much. A
goal that ends inside Instagram (`messages`, `profile_visits`) takes no Facebook placement. `post_id` is the post's id, its share code (an 11-character code from the post's link) or its link,
looked up among the account's own posts. `end_date` is required as before, unless `no_end: true` is asked for: a
campaign that runs until someone pauses it (still created paused, still approved, and nothing then caps its total).
A lead form asks the full name and the phone, then up to 5 questions of its own (`form_questions`, each
`{question, options}`; the older `form_question` is one more written question): with 2–10 `options` the person
picks one answer from the list (Meta's multiple choice: a `CUSTOM` question with `options`), without them they
write a short answer; a question or an answer is at most 80 characters, and the preview lists each with its
answers. The questions are the person's own words, or, asked so, a lead card's own fields from the CRM
(`crm:lead_fields`, amoCRM's `/leads/custom_fields`: each field's name and options copied exactly, so amoCRM's
Facebook form matching puts each answer into its field; a multiselect there still takes one answer in the form).
Never a question about health (pregnancy, breastfeeding, tumours, cysts): Meta refuses it. The Marketing API documents
no question with several answers ticked (Ads Manager's «Allow multiple responses» is set there by hand; its other
checkboxes are consent ticks under a custom disclaimer) and no placeholder: the targetologist says so. Each question's
and answer's key on Meta is its words in plain letters; the Leads sheet shows them in the form's own words, read back
from the form's questions.
The people a lead form brings are on Marketing → Messages → Orders → Leads within 5 minutes, with the phone they left
(docs/seller-desk.md → Lead forms). A lead form needs `META_LEADFORM_PRIVACY_URL` (the company's privacy page, which Meta shows on the form), the token's
`leads_retrieval` and `pages_manage_ads`, and the page's one-time acceptance of Meta's Lead Ads terms; without one of
them the campaign is made with the `messages` goal, and the preview and the answer say why and what fixes it.

### Readiness (what a brand lacks to launch ads and to post)

`ads:readiness` (meta-ads) and `social:publish_readiness` (instagram) say, brand by brand of `META_BRANDS` (or the
company's one account), what stops a launch or a post. Always from the settings: the ad account, page and Instagram ids,
the token (`ads_token`, else `META_SYSTEM_USER_TOKEN`; an Instagram-login `IGAA…` token cannot run ads), the system
switched to real, and the page its own (one Facebook page for two brands is said: `page_own`). Then, with the real
system, from Meta, only reading: the token's `ads_management`/`ads_read`/`instagram_basic` (without `instagram_basic`
Meta hides every Instagram account, so the links below answer null with `needs`), the ad
account found and `ACTIVE`, a payment method (`funding_source_details`; null when Meta will not say), the daily limit
`ADS_MAX_DAILY_BUDGET` against the account's currency (under 10 000 in so'm stops every campaign), the token's own user
among the ad account's assigned users with `ADVERTISE` or `MANAGE` (`account_role`: reading needs no role, so RB
Academy's new account read fine and passed every other check while Meta refused every new ad, 2026-11-24; null for an
ad account of no business), the same user's role on the brand's Facebook page (`page_role`: `ADVERTISE` or `MANAGE` to
make ads in the page's name; for posting `CREATE_CONTENT` or `MANAGE`, for answering Direct through the page
`MESSAGING` or `MANAGE`; read from Meta's list of the user's pages, `me/accounts`, else the page's assigned users within
its business; a permission granted to the token is not a role on the page — the owner, 2026-12-03: «yetarli role
berilmagan»ni ham tekshirsin; null when Meta will not say, with `needs: pages_show_list`), an ad creative from the
brand's newest post checked by Meta with validate_only (`app_live`:
a token of a Meta app in development mode reads, makes campaigns and ad sets, and is refused the ad itself — «…создана
приложением в режиме разработки. Приложение должно быть общедоступно», a client 2026-11-25, after the owner had
approved; false only for that refusal, with `fix`: make the app Live, which needs the business portfolio verified, or
use a Live app's token; `launch_check` checks the very post the same way, `creative_check`), Meta's
non-discrimination policy accepted by an admin of the business (`policy`: until then every ad is refused at the very
last step, «Certification Required», subcode 2859024 — a client's account, 2026-11-28, after the campaign, the ad set and the
creative had been made; Meta says it only for an ad that has an ad set, so it is asked with an ad and its `adset_spec`
under a campaign already in the account, validate_only; no row when there is no campaign to ask under), the page linked to
that Instagram account, the account added to the ad account, whether a lead form can run (optional); for posting, the
account read with its token, `instagram_content_publish` (null for an Instagram-login token: Meta says it only on
posting) and today's quota (`content_publishing_limit`). Each check is `{id, ok: true|false|null}` plus its details;
`missing` = the ones that stop it; `goals` = each kind of campaign (`messages`, `profile_visits`, `engagement`,
`link_clicks`, `reach`, `video_views`, `lead_form`) with ok and the checks that stop it (a lead form also needs its own).
Both tools are `optional` in their contracts (a system may leave them out). The page **Marketing → Connections → Readiness** shows a card per brand with both
lists and what fixes each; opening it reads the last check (`run/readiness.json`, states and names only), "Check" asks
Meta again through `agentco read <capability>:<tool>` in a process of its own (the company's keys, as its runtime has
them, never in the pages' server; a tool that changes something is refused). The targetologist and SMM have the tools.
Posting: photos, reels, stories and carousels (`kind: carousel`, 2–10 pictures and videos in `media_urls`, in their
order: each slide its own container with `is_carousel_item`, then one `CAROUSEL` container) from public https links.

### Can it be launched? (launch_check)

«Can you…?» is answered by a test on that brand's account, never from what was written down earlier: an agent that
answers from its own earlier messages can go on saying something cannot be done after the tool has learnt to do it.
`ads:launch_check` (meta-ads, read-only, `optional` in the contract) takes the same arguments as `create_campaign` and
makes nothing: the brand's readiness (above), the campaign as `create_campaign` checks it (its dry run: goal, limits,
placements, files), the post found among the account's posts and promotable (`boost_eligibility_info`; a picture for
`video_views` is a no), the interests, cities and regions found on Meta (`place`, with Meta's name for each), and Meta's
own validation (`execution_options: validate_only`: Meta checks it and creates nothing; an id it should ever return is
deleted at once) of the campaign (`meta_validate`) and of the very ad set (`meta_adset`: the place, the people, the
placements, the budget, the destination) under a campaign of the same goal already in the account with no budget of its
own and no ad set of another optimisation (Meta keeps one optimisation in a lowest-cost campaign: a link_clicks set
tested under a profile-visit traffic campaign is refused «The same optimisation for ad delivery selection is
required…», though `create_campaign` makes a new campaign; none there: not tested, and no check says it was). What is
not given yet (the post, the budget, the end date) is left out or assumed and said (`assumed`). `can` true, false
(`missing`) or null (`unknown`); Meta's call limit of the hour is never a no: `limited` with `say`, the reason to tell
the person. The targetologist runs it before every launch and whenever asked «can you…»; the CMO hands every ads
question to the targetologist at once and relays its answer as it is.

**What became of a change.** An approval's outcome reaches the person in the bot, never the agents' conversation, so an
agent asked later may not know whether a pause was approved or whether Meta made it. `ads:campaign_stats` reads it from
the company's approvals (meta-ads `bind()`s to the database; `ApprovalManager.calls`): each campaign's `changes` of the
last 3 days (approval number, pause, activate, budget or create, waiting, done, failed = approved but Meta did not make
it, rejected, expired; when, on the company's clock) and the new campaigns still `waiting`. An ad account Meta has
stopped is said as `account_problem` (UNSETTLED with its balance due, DISABLED…): Meta makes no change there and runs
none of its ads until it is settled in Ads Manager, though its campaigns still say ACTIVE.

**The launch in short questions** (the targetologist's instructions and the playbook's `ads-launch`): one message of
numbered short lines, each with its proposal in brackets — brand, goal (Direct messages, link clicks + the link, a lead
form, reach, video views, profile visits, engagement), the post's link or the video sent, where, age, gender (women,
men, everyone), interests, daily budget and days, placements (Reels and Stories, all of Instagram, automatic). What the
person leaves to it, it decides from the brand's data (the age and gender that brought results cheapest in `ads_report`,
else the account's followers; Advantage+ only with no data) and says in a few words; then `launch_check`, and
`create_campaign` with `start: true`: one approval and it runs. **A video sent in the chat** is the ad itself (`media`:
an ad only, never on the profile): a video sent is not a video to post. Asked to put it on the profile too, the
targetologist posts it first (`planner:schedule_post` takes the chat's file name: the planner posts it from the
company's `videos/` folder, where `create_campaign` reads files too) and makes the ad from that post once it is out:
`planner:scheduled_posts` lists the posts of the last 24 hours with their link (`status: published`).

### The ads report (ads_report)

The marketolog team's report (`report.py`), the targetologist's main reading: for the last N full days (or `since` /
`until`; today's partial day only with `include_today`, all on the company's clock) a row per campaign, ad set or ad
with its status, goal, budget, dates, audience (ad sets), creative and Meta's review (ads), spend, impressions, reach,
frequency, link clicks, CTR, CPM, CPC, the result its goal optimizes for (conversations, leads, profile visits,
ThruPlays, link clicks, reach) and its cost, the people it brought, the same for the period before with the change in
%, and `flags`: facts for the playbook's `ads-analysis` rules (in review or disapproved, learning or learning limited,
frequency in the warning or critical band, link CTR −20%, CPM +30%, cost per result +50% on at least 5 results, money
spent with no result), never verdicts. Totals carry one result only when every campaign that spent optimizes for the
same goal. `breakdown`: `age_gender`, `placement`, `region` or `country`, each segment with its share of the spend,
its leads and conversations, and `cheapest` (the segments where one result cost least, with 3+ results). `goal`
(create_campaign's names: `lead_form`, `messages`…) keeps only the campaigns whose ad sets optimize for it, so each
segment's cost per result is that goal's: without it mixed goals give no cost per result (`note_goals`). Where leads
came cheapest is `ads_report(breakdown: region, goal: lead_form, days: 90)`; a region the ads never reached is not in
it. A result Meta gives no split of (Direct conversations by region: counted in the totals, 0 in every region) is taken
out of every segment with `note_results`: unknown, never 0. An ad set's row
names its `interests` (behaviours and life events too; the audience line names them, exclusions after them) by Meta's
name, so the targetologist keeps the interests of the ad sets that brought results cheapest when a new ad is left to it.
Every row also carries what people did with the ad itself (`engagement`: reactions, comments, shares, saves, page likes,
from Meta's `actions`) and, for a video, how far it was watched (`video`: 3-second plays, ThruPlays, the average watch
time, the plays that reached 25, 50, 75 and 100 %; an account whose API version refuses those fields is read without
them). Each row carries Meta's own reasons it is not shown (`issues`, from `issues_info`); a campaign or ad set row
also its ads Meta keeps off (`ads_not_shown`: WITH_ISSUES or DISAPPROVED, with Meta's words, and a flag), because a
campaign and its ad set say ACTIVE while their only ad does not run; `campaign_stats` says the same per campaign.
Read-only (GET), demo answers marked; the analyst and the CMO have it too.

A lead ad's row (and its campaign's and ad set's) carries `lead_form`, and so does a running lead campaign's row of
`campaign_stats` (the CMO's reading: its ads read in one call): the form as people see it, read from Meta then
(its id from the creative's button, `call_to_action.value.lead_gen_form_id`, or a dark ad's `object_story_spec`; the
form's `questions` with each choice's answers; once a form a process, at most 10 new forms a report, a form Meta will
not give left out). What a running form asks is this, never a `launch_check` preview: launch_check tests a new campaign
from the arguments given, and a short summary passed between agents can lose a question's answers that Meta still has.

### Everything around the ads (the targetologist's picture)

The targetologist sees every part before a verdict — the profile, the stories, the likes and comments, competitors.
Beside `ads_report` it holds:

- `ads:ad_comments(days)`: the comments under the ads themselves of the last N days (the ads that ran, the ones that
  spent most first, at most 15 Instagram posts: an ad made from our post, or a post made only for the ad), each with
  its date, likes, whether the company answered, and the ad and campaign it is under, every ad's comment count; never
  who wrote them, the company's own replies left out. It needs `instagram_basic` and `instagram_manage_comments` on the
  ads token; without them it says so.
- `social:stories`: the stories up now (Instagram keeps a story and its numbers for its 24 hours only) with reach,
  views, replies, shares, follows, profile visits, link taps and how people moved through it (taps forward and back,
  exits, swipes to the next account, `exits_pct`). Meta gives apps no likes of a story; the answer says so. The hourly
  read keeps each story's last numbers in `marketing_stories`, so `brand_page` gives the last 30 days of them.
- `social:comments` (under our posts), `social:competitor_posts` (a competitor's profile, its best and recent posts),
  `social:post_stats`, `social:account_stats` and `account_days`, `social:direct_messages` and `brand_page`.

When it worked: `brand_page`'s `best_times` reads every kept post (90 days) and story (30 days) by the hour and the
weekday it went up, on the company's clock — posts, average reach and engagement, the stories' views and the share who
left — and names the best hour and weekday among those with at least 2 posts; `post_stats` gives `best_hours` and
`best_days` of its own posts; `ads_report(breakdown: hour)` gives each hour of the day in the ad account's time zone with
`cheapest_hours` (3+ results) and `best_ctr_hours` (1000+ impressions), asking Meta no reach by the hour (it gives none);
and `planner:best_times` says when the followers are online. A daily budget is spread over the day by Meta: hours are
set only on a lifetime budget, in Ads Manager, which the answer says.

The playbook's `ads-analysis` reads them: a video most people leave before the offer needs a new start, not a bigger
budget; the same question under an ad many times means its words leave it out.

## Connecting a real account (per client)

In the client's own Meta Business Manager:

1. The Instagram account is a business or creator account, linked to the company's Facebook Page.
2. Business settings → System users → add one (Admin), give it the Page, the Instagram account and the ad account.
3. Generate its token with: `instagram_basic`, `instagram_manage_insights`, `instagram_manage_comments`,
   `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`, `ads_management`, `ads_read`,
   `business_management`.
4. The web pages → **Connections** → **Connect** `social` and `ads`, pasting: `META_SYSTEM_USER_TOKEN`,
   `META_IG_USER_ID`, `META_AD_ACCOUNT_ID` (act_…), `META_PAGE_ID`. Optional: `ADS_MAX_DAILY_BUDGET`, `ADS_MAX_DAYS`,
   `META_API_VERSION` (default v25.0).
5. Also set a spending limit on the ad account in Business Manager: a second guard outside our code.

Real mode follows the calls Imir runs live, and the tests check them against a fake Meta. Try it on a test account first.

## Several brands (one company, many Instagram and ad accounts)

A distributor with several brands keeps one Instagram account, Page and ad account per brand. They are added on the
web pages, **Marketing → Connections → Brands** (`settings.manage` to change, `marketing.view` to see;
`agentco/apps/pages/services/brands.py`, `frontend/src/pages/monitor/marketing/Brands.tsx`): a card per brand with its
IDs, its competitors and the token each part is read with, and a dialog to add, change or remove one. A token is the
company's main one (`META_SYSTEM_USER_TOKEN`), one another brand already uses (one Business token for several ad
accounts), or the brand's own, pasted there and kept as `IG_TOKEN_<KEY>` / `META_ADS_TOKEN_<KEY>`; no other secret of
the company can be chosen, a token never comes back to the page or into the audit (`marketing.brand_saved`,
`marketing.brand_removed`: fields and key names only), a brand's own token no brand uses any more is taken out, fields
the page does not know are kept, and a setting that cannot be read is never written over. A brand's name is its
history on the Marketing pages, so the dialog says so before a name changes. The company restarts after each change.

The company's main token (`META_SYSTEM_USER_TOKEN`) is set once on Data → Connections → Meta ads (or Instagram) → Keys,
the same for every department. **Check** asks Meta, only reading, in a process of its own (`agentco read`, as Readiness
does): on a brand's card, that brand; in its dialog, the brand as typed, before it is saved (its fields and a pasted
token go to that process's standard input, `agentco read --env-stdin`, never into `.env`).
Each check is ✓, ✗ with what fixes it, or unknown: the IDs and tokens (`social:account_check`: each token opens Meta,
whose it is, its kind, until when and its permissions; the Instagram account ID opens the brand's own username; the
page is linked to the brand's own Instagram, not another brand's; the ads token; the ad account is active and has the
brand's Instagram; each competitor is found by business discovery), then the ads and the posts as Readiness checks
them, then its Instagram Direct. Readiness's own Check does the same for every brand at once. The ads say first
whether a campaign can be launched at all, then each kind of campaign (a Direct messages campaign also needs the
brand's Direct to work); the posts say each format: photo, carousel, Reels and Story (Meta publishes a Story only for a
business account, not a creator's; a video's file goes straight to Meta, a picture's needs a public link, through the
Higgsfield account or keys: Posting a file sent in a chat, below). Instagram Direct
(`social:direct_readiness`, only reading, nothing is sent) checks both ways the AI seller can use: the brand card's
own Instagram-login token ("Generate access token": reads and answers as the account, the account subscribed) and the
company's Meta app (the main token through the brand's page and its page token: `instagram_manage_messages` and
`pages_manage_metadata`, the page subscribed), each line prefixed `card_` or `meta_`; then the company's: the app secret
(`META_APP_SECRET`, proven against the main token's Meta app with client_credentials; another value can only be the
Instagram app's secret, which signs the messages of accounts subscribed through Instagram login), the verify token, and
the seller's webhook reachable (a wrong verify token gets its 403). Ready when one way reads, answers and is subscribed. A check shows the
brand's main jobs one under another (can it launch ads, can it post, does Direct work, are its IDs and tokens in order),
each yes or no in one line; "What is missing" opens under it only what stops that job and what fixes it, "All checks"
every line. A line Meta refused only for its hourly call limit is "not checked", never ✗. The card shows which IDs are
filled in (✓) or not (✗), never the numbers. A brand's own token is pasted (and replaced) in its
dialog; the main token is set once on Data → Connections → Meta ads (or Instagram), and so is the second ads
token `META_ADS_TOKEN` (for ad accounts the system user cannot reach), which any brand may then choose as its ads
token. The Meta ads check (`agentco check meta-ads --real`, the Connections page's Check) asks Meta about every token
the ads use (`probe`: works and whose, or Meta's words, with the brands that use it; never a value). So no key of the brands is ever typed into `.env` by hand; on a two-server install every one of them, the main
token and the Instagram tokens included, is kept in the company's database (docs/two-servers.md).

What the page writes is one setting in the company's `.env` (its own data: never in a repository; on a two-server
install its database), which can also be written by hand: `META_BRANDS`, a JSON object, one entry per brand —

```json
{"brand1": {"name": "Brand 1", "instagram": "brand1_official", "ig_user_id": "1784…", "ig_token": "IG_TOKEN_BRAND1",
            "page_id": "…", "ad_account_id": "…", "business_id": "…"}}
```

- `ig_token` is the **name** of the `.env` key that holds that account's own token (put the token itself under that
  name). An Instagram-login token (`IGAA…`) is read through graph.instagram.com, a Business one (`EAA…`) through
  graph.facebook.com; without `ig_token` the company's `META_SYSTEM_USER_TOKEN` is used. `ads_token` does the same for
  the ad account.
- Every `social` and `ads` tool then takes `brand` (its key, name or Instagram username). Without it,
  `account_stats`, `ad_account` and `campaign_stats` answer for every brand, one by one, with their sums (never adding up
  two currencies) and an `errors` list of the brands that could not be read; a change to a campaign finds its brand from
  the campaign's own ad account; everything else asks which brand. Nothing is ever done on a guessed brand.
- The owner's business page shows the followers and the 7-day reach of every brand (`social.followers`,
  `social.reach_week`) next to the ad spend (`ads.spend_today`), each with a row per brand.
- Without `META_BRANDS` the connectors are the one account of `META_IG_USER_ID` / `META_AD_ACCOUNT_ID`, as before.
- Competitors (`competitor_posts`) are read through Instagram business discovery, which exists only for a Facebook
  token with `instagram_basic` linked to the Instagram account: an Instagram-login token cannot read them. A brand's
  `"competitors": ["rival.one", "rival_two"]` (Instagram usernames) are the ones the Marketing pages compare it with.
- The seller desk's two (docs/seller-desk.md → A brand the seller does not answer): `"seller_ai": false` keeps the AI
  seller from answering the brand's customers (the dialog's **AI seller**; left out = it answers), and
  `"amo_sources": ["23400083"]` are the amoCRM sources its chats come through (a link to one of its amoCRM leads,
  pasted, is read once for its source), so an amoCRM chat is known as the brand's.

## Instagram Direct (`social:direct_messages`)

The SMM manager, the analyst, the targetologist and the CMO read the account's Direct conversations of the last days:
the last messages of each, who wrote them (customer or company), who is **waiting** for an answer and whether
Instagram's 24-hour reply window is still open. Customers are numbered (`#1`), never named: the agents group what
people ask and say which conversations need a person now. Reading needs `instagram_business_manage_messages` on the
token and the Meta app in Live mode with Advanced Access; without them Meta answers with no conversations, and the
tool says so. Answering customers is the seller desk's (docs/seller-desk.md: Marketing → Messages).

## Marketing pages (Analytics, Messages, Connections)

In the web pages' menu the Marketing department unfolds into its own pages (`marketing.view`; the owner and the admin
role have it, `marketing.0001`; an account limited to the `marketing` department keeps them, `permissions.DEPARTMENT_PAGES`):

| Page | Address | What is on it |
|---|---|---|
| Analytics | `#marketing-analytics` | One brand at a time (the brand with most followers first; no "every brand"), the last 30 days: six numbers (followers, new followers, reach, views, average likes with the engagement rate, reels watch time with the video views), followers' growth and reach by day, the latest posts' likes and reels' watch time, **Ads and leads** (below), **Who wrote and from where** (below), the competitors (their followers beside ours, topics: us and them, what they posted on topics we have none of), the audience as people (cities, age, gender: each share of today's followers, an estimate) and the months |
| Messages | `#marketing-messages` | The seller desk (docs/seller-desk.md; `seller.view`): every Telegram, Instagram and amoCRM conversation of the company's seller with its customers (conversations, orders and leads, demand); staff answer from there, take a customer from the AI and give them back, and switch the AI per channel |
| Connections | `#marketing-connections` | Brands (each brand's Instagram, page and ad account ids, competitors and tokens: Several brands, above; changed with `settings.manage`), then Readiness (above: what each brand lacks to launch ads and to post). The AI seller's own Telegram bot is connected here too (`seller.manage`, docs/seller-desk.md). Every system the agents work with (Instagram, the ads, amoCRM, the posting calendar, the sales system, voice, video) is set once on Data → Connections, the same for every department; a key is one for the whole company. Its list of systems (`/api/marketing/connections`) shows only those the marketing department alone uses (`Data.connections(department=…)`) |

**Where the numbers come from.** The runtime's own thread (`agentco/apps/marketing/sync.py` `marketing_tick`, every
minute, from `agentco/runtime/__main__.py`) reads, every hour, through the company's `social` connector — the instagram
connector, once per brand of `META_BRANDS` — each brand's account (followers, the last 24 hours, the audience), its
stories up now (`social:stories`, kept in `marketing_stories`: Instagram forgets a story after its 24 hours, the last
hourly reading stays), its last 30 days day by day (`social:account_days`: reach and new followers; the followers of a
day before the first reading are counted back from today's followers and each later day's new followers), its posts of
the last 30 days, its competitors (`competitor_posts`, at most once a day each: the brand's `competitors` in
`META_BRANDS`, or `MARKETING_COMPETITORS` for a single account; the first time `days: 60`, page by page through
business discovery's cursor, at most 8 pages of 25, then each day from the newest kept post; the posts read are added
to the kept ones, one a link with the newest numbers, and only the last `RIVAL_DAYS` (60) are kept; a read that fails
keeps them; our own posts are read 60 days back once too, `post_stats(days=60, limit=50)`; which were read back is kept
in `marketing_sync` counts `rivals_back` and `posts_back`) and its Direct conversations, into the `marketing` app's
tables (`marketing_days`: a row per brand and day, so the followers keep a history Instagram itself does not give;
`marketing_posts`; `marketing_rivals`; `marketing_threads`; `marketing_sync`). A post's topics ("Topics: us and them",
ours and theirs over the same last 60 days) are found by words in its caption (`agentco/apps/marketing/topics.py`). A
demo connector is never read; a brand that could not be read (a missing token, Meta refusing) is named on the pages and
the others are kept. Only the brands given an Instagram account (`ig_user_id`) are read for it, and a brand given one
since the last reading (just added, or its account just set) is read within a minute, not at the next hour
(`sync.due`: the last reading keeps the brands it read in `counts.names`); so is a brand saved on Marketing →
Connections (its IDs or tokens changed: `sync.setup_of`, a fingerprint of META_BRANDS and the tokens they use, hashed,
kept in `counts.setup`) and a system switched from demo to its real data (a demo answer is kept as `counts.demo` and
asked again every beat, which costs nothing). The Analytics page asks again by itself every 20 seconds while a brand is
being read, and says when Instagram or the ads are in demo mode. The Analytics and Messages pages list the company's
brands as they are now in `META_BRANDS` (none: nothing is read or shown, never the company's leftover one account
`META_IG_USER_ID`, which the agents' own tools may still use): a brand removed is no longer shown (what was read of it
stays kept and comes back with it), a brand just added is listed, and each brand shows only the parts it was given. For
a part it lacks, Instagram (`ig_user_id`, or its token's name has no value) or the ad account (`ad_account_id`, its
token), the headings stay and the page says which of them is missing instead of the numbers. Opening a page never calls
Meta. The log says `marketing: 5/6 brand(s) read, 15 posts, 0 Direct conversations; not read: Brand F`.

**Setting it up.** The social connector real (`agentco add instagram --capability social --mode real`) with its
tokens, and `META_BRANDS` for several brands (above), each with its `competitors` (Instagram usernames: reading them
needs a Facebook token with `instagram_basic`, business discovery). Direct needs `instagram_business_manage_messages`
and the Meta app in Live mode.

### Ads and leads

`ads:campaign_stats` counts, for each campaign, the people it brought besides its clicks: **leads** (Meta's `lead`,
which counts every lead; its parts `onsite_conversion.lead_grouped` and the pixel's are never added to it, the largest
is taken), **Direct/Messenger conversations started** (`onsite_conversion.messaging_conversation_started_7d`: within 7
days of the click), 3-second **video views**, and the cost of a lead and of a conversation. A campaign is judged by its
own goal (the ad sets' `optimization_goal`, as the marketolog team's ads report does): a messages campaign's
result is its conversations, a leads campaign's its leads, else its objective's result (link clicks, engagement,
reach). `by_day=true` adds the account's numbers day by day (one more read, `time_increment=1`).

The runtime keeps each brand's ad account beside its Instagram (`marketing_tick`, source `meta_ads` in
`marketing_sync`, every hour): `marketing_ad_days` (a row per brand and day: spend, impressions, clicks, leads,
conversations, video views; a day nothing ran is kept as 0, since Meta leaves it out; the 30 days before the window
are read once, so the page can set the last 30 days against them) and `marketing_campaigns` (each campaign's settings
and its last 30 days; one Meta no longer lists is dropped). The brands read are those with an `ad_account_id` in
`META_BRANDS` (else the company's one account in `.env`); a demo connector is never kept. The Analytics page shows it
for the brand (or the company's one account, said so, when the brand has none): six numbers (ad spend, people from ads
= leads + conversations, cost per person, leads and cost per lead, Direct conversations and their cost, link clicks
and CTR), each set against the 30 days before only when all of them are kept, spend and people by day, and the
campaigns with their result, its cost, leads, conversations, CTR, frequency and the connector's warnings.

The page no longer shows who wrote to the seller and from where (the owner, 2026-11-24): those counts are the agents'
only, through `seller-desk:lead_stats`.

**The targetologist's whole picture.** Zayn (marketing.ads) has `social:account_stats`, `account_days`, `post_stats`
and `direct_messages` beside the ads tools, and `seller-desk:lead_stats` (also given to the analyst and the CMO): the
seller desk's customers of the last 1–90 days (docs/seller-desk.md), counted, never a name or a phone — the customers
who wrote for the first time by channel and by where they came from (an Instagram ad — Meta's referral names the ad —,
a post, a story, an ig.me or Telegram link, by themselves), the ads that brought most people, and the leads, orders
and handoffs the seller saved (and how many came from ads). Meta's leads and conversations and the desk's customers
are counted apart and can differ. What a customer really costs is the ad spend divided by the leads and orders that
came from ads, said with the numbers divided.

**A video for an ad, sent in the chat.** A video sent to the bot in a private chat goes to the targetologist when the
video studio is not connected; a photo or a video does when the chat was switched to it (`/ads`; any other photo stays
a paper to read, a receipt or a document): kept in the company's `videos/` as `<date>-<time>-<code>-video.mp4` (only
this server's user reads it; deleted after 7 days, `scheduler.SENT_DAYS`), the bot asks what to do with it (below), and
the next words reach Zayn with the file's name: it does what the person asks (for an ad, `create_campaign` takes that
name as its media). Through Telegram's cloud a file is at most 20 MB; with a Telegram Bot API server of the company's
own (`TELEGRAM_API_URL`, `agentco/telegram_api.py`), 2000 MB.

**Posting a file sent in a chat** (the owner, 2026-11-30: «agentga video tashlab story yoki post yoki reels joyla desam yoki
karusel desam» — the targetologist said the file could not be posted). `social:publish_post` takes the file's name as it came
in the chat (`media_url`; a carousel's `media_urls`, 2–10 in their order) as well as a public https link, and posts at once
after one approval: a reel, a story, a photo or a carousel. Why it did not before: with the video studio connected a sent file
is kept in `video/inbox/`, which the planner and `watch_video` did not read, and `publish_post` took links only.

| What | How it reaches Instagram | Checked before anyone is asked |
|---|---|---|
| A video (reel, story, a carousel's video) | straight from the file: Meta's resumable upload (`upload_type=resumable`, then rupload.facebook.com), with a Facebook token (EAA…); a brand with an Instagram-login token (IG…) by a public link | really an MP4 or MOV; a reel 3 s–15 min, 300 MB; a story 3–60 s, 100 MB |
| A photo (post, story, a carousel's) | made a JPEG here (turned as held, at most 1440 wide and 8 MB), put on the company's own Higgsfield storage for a lasting public link (the subscription's, else the API keys'), which Meta fetches | a readable picture up to 25 MB; a link can be made here |

Instagram takes pictures only from a public link, so a posted picture stays on Higgsfield's storage, behind a link nobody is
given. A picture of another shape keeps all of it: its edges are filled with itself, blurred (a story 9:16; on the profile
4:5–1.91:1; a carousel's later pictures get the first slide's frame, to which Instagram would cut them); the approval says so.
Nothing is sent or uploaded before the approval. Files are named, never a path, and read only in `video/inbox`, `videos`,
`video/out`, `ads` and `media` (`marketplace/connectors/instagram/files.py`). `watch_video`, `study_video` and the Instagram
planner read the studio's inbox too.

Who does it: the CMO hands a sent file that is for Instagram to the targetologist, who posts it itself; SMM and the studio can
too. No caption given: the targetologist writes one, shows it and asks once. A photo or video sent without words gets buttons
to post it (`CompanyAPI.sent_choices`: Reels or Post, Story, several files a carousel). At a set time: the planner
(`ig-planner`; a company whose `planner` is Metricool in demo plans nothing for real).

**Words first, then the video** (the owner, 2026-11-25: the words were answered without the video, then «video saved,
what should I do with it?»). Words that say a photo or video is coming («shu videoni tahlil qil», «men yuborgan
videodan reklama qil», «отправил видео», "this video") when the chat sent none in the last 10 minutes wait up to 15
seconds for it (a video comes only once it is uploaded; "typing…" meanwhile): the photo or video without words that
comes then is kept and goes with those words as one question. One that comes later, without words, within 5 minutes of
the person's last words and with nothing between, goes with those words too («sent right after these words: do with
it what they ask»), once; later, or after other words, it is only kept, as before. `telegram.py` `_file_on_its_way`,
`_words_before` (`FILE_WAIT`, `FILE_FOLLOW_SECONDS`).

**A file or a link alone: «what should I do with it?»** (the owner, 2026-11-26: «video tashlansa tushganda so'rasin
buni nima qilay deb, yoki reels urli tashlansa shunga o'xshash»). A photo or video sent without words (and not going
with the words before it) is kept, and the bot asks at once: «🎞 Video olindi (720×1280, 17 s). Bu video bilan nima
qilay?», with a button for each thing someone this person may ask does with it (`CompanyAPI.sent_choices`): 🎯 an ad
(someone's real `ads:create_campaign`), ✂️ editing (the video studio; a photo: a video made of it), 🔎 watching it
(someone's real `video:watch_video`). A press is the words typed («Shu videodan reklama (target) qil.»), so it goes the
usual way with the file's name; the buttons go away. A video's link sent alone (a reel, YouTube, TikTok, an .mp4) gets
the same question with the link in it (an ad only from an Instagram link: ours, or nothing); a link with words, or one
nobody here takes, goes on as before. A picture or video narrower than 500 px is said at once when an ad is among the
choices: Meta never shows such an ad on Instagram, so the person is asked for the original, sent as a file (📎 → File).
The bot never makes a file smaller: of the file Telegram has and its other qualities (Bot API 9.4 `qualities`) the one
with the most pixels a bot may fetch is taken; what the sender's app made smaller before sending is not there to have.
`telegram.py` `_what_now`, `_bare_link`, `_best_quality`; strings `what_*`, `do_*` in setup_text.MESSAGES.

**The next day.** The bot remembers each photo and video a chat sent, with the message it came in, for 7 days (in the
company's `run/`, so a restart forgets nothing): words that **reply** to that message reach its agent with the file's
name (a file sent before the bot kept files is kept then, when the words are about a video or a post); words about a
video, a photo, a post or an ad that name none bring the chat's last five with their times, and the agent asks which
one when it is not clear. An answer that names one of them goes as a reply to the message it came in, the name read as
"this video": the person sees which one they are asked about, says yes, and the agent does it (an ad or a post still
waits for its approval). `telegram.py` `_files`, `_replied_file`, `_recent_note`, `_quote_file`.

**The targetologist's posts, stories and captions.** Zayn also has the planner (`planner:channels`, `best_times`,
`scheduled_posts`, `schedule_post`, `cancel_post`; with the instagram-planner package, a video on one brand's account
at a set time, approved first, published by the package) and `social:publish_readiness`. A caption is written from the
video after `video:watch_video`: the hook first, what the video really shows, one call to action, 3–5 hashtags, at most
2200 characters; a story takes none. `best_times` offers only hours still ahead, each hour at most twice, so several
hours show; `watch_video` finds a brand's own post by its key, name or Instagram username, as the instagram connector.

## Images and videos (Higgsfield)

Ask for a post and the answer is one message: the picture (or video) as a file, with the post's text as its caption.

```
/marketing Juma uchun burger posti tayyorla
```

The CMO hands the post to the SMM agent (Zubayr), which writes the text and makes the picture with Higgsfield. Making
it needs no approval and shows no prompts: it is private and costs cents, and code keeps it under `HIGGSFIELD_MAX_USD`
per generation and within the company's daily budget, where its cost is counted. Publishing to Instagram is a separate
step, only when asked, and it waits for the owner's approval with the exact post. Only the SMM agent
generates; it also writes the concepts and prompts (the creative agent was folded into SMM).

A person who does social media is given that agent, not the CMO (who can reach the whole department):

```
/invite Malika Karimova, SMM, marketing.smm
```

She reaches only Zubayr: she gets her pictures and texts the same way, and through it she cannot reach the CMO, the
ads agent or anything they saved. She cannot approve publishing or ad spending: those wait for the owner, or for whoever
`approver_for` names.

Connecting a real Higgsfield account: create an API key at console.higgsfield.ai (pay as you go in US dollars; only
completed generations are charged), then the web pages → **Connections** → Higgsfield → **Connect**, paste the key id and secret.
Images work at once (Soul 2). For video, open the model you want in the Higgsfield console and copy its path and an
example request into the company's `.env`:

```
HIGGSFIELD_VIDEO_MODEL=<the model's path>
HIGGSFIELD_VIDEO_BODY={"prompt": "{prompt}", "image_url": "{start_image_url}", "duration": "{seconds}"}
```

Money is limited in code: no single generation above `HIGGSFIELD_MAX_USD` (default 3) is made, and none once the
day's budget is spent.
A generation that takes longer than a few minutes comes back with its request id; the agent checks it again later
(`generation_status`). Results stay at Higgsfield for at least seven days, long enough to publish.

Built from Higgsfield's public API docs and checked against a fake Higgsfield; not yet run against a real account.

### Pictures with OpenAI instead (connector `openai-images`)

A company can make its pictures with OpenAI's Image API instead (`connectors: creative: {use: openai-images, mode:
real}`, the key `OPENAI_API_KEY` in its `.env`). It makes pictures only; the contract's video tools answer that it makes
none. The picture comes back as bytes, not a link: it is kept for two days in the platform's own temporary folder
(`media.keep_file`), the engine takes it only from there, a Telegram bot sends it from the file, and an app or the
telegram-account bridge fetches it with `GET /v1/media/<ref>` and the front's key. gpt-image-2 by default
(`OPENAI_IMAGE_MODEL`), quality `OPENAI_IMAGE_QUALITY` (low about 13 s and $0.006 a square picture, medium about 33 s and
$0.053, high $0.211), JPEG (`OPENAI_IMAGE_FORMAT`). Money is limited in code like Higgsfield's: no picture above
`OPENAI_IMAGE_MAX_USD` (default 0.30) or without a known price, every price within the day's budget, counted from the
tokens OpenAI reports. The seller (marketing.seller) may make one approximate picture when a customer asks to see how
their sign would look.

## Watching videos (`video:watch_video`, `video:study_video`)

The analyst, SMM, the video editor, the targetologist, the seller and the CMO can **watch** a video, not only read its
numbers: the CMO looks at what it is shown itself, and what is to be made of it still goes to its colleague; the chat's
note on a file sent to it says so when it has the tool. Ported from the marketolog team (its `video_watch` with `deep.py` and `sound.py`, `video_study`, the video-deep-analysis skill); how to use it is
the playbook topic `video-analysis`.

- **`watch_video`** — the agent watches it itself, the first tool for any video. The video is downloaded here; frames
  across it (dense on the first 3 seconds, the hook) go back with the answer as **pictures**: contact sheets, every
  frame labelled `#n time` (12 frames for a clip, about one a minute for a long video, `frames` 4–96, `fps` 0.2–5 frame
  by frame, `start`/`end` for a close look). The speech comes as a transcript through the company's speech service
  (`OPENROUTER_API_KEY`, `GROQ_API_KEY` or `ELEVENLABS_API_KEY`; without one the words are not transcribed and the
  answer says so). A video or a part up to 5 minutes also gets the **deep breakdown measured here**, free (ffmpeg,
  Pillow, numpy): every cut and shot with one frame of each (a picture), shot lengths and cuts per minute, a timeline,
  cuts on musical accents and beats against chance, loudness hits, silences, colours per shot (a picture), and the sound
  second by second (speech / music / silence, loudness, the voice's pitch, intonation and pace, emphasis, effects); a
  longer video a light map to find the parts worth a close look. Carousels and photo posts come slide by slide.
  It costs only the transcript (cents), and runs without approval like making an image.
- **`study_video`** — Gemini watches it: with `GEMINI_API_KEY` through Google's own API, else (the owner, 2026-11-26)
  the same model through OpenRouter with the company's `OPENROUTER_API_KEY`, the key voice messages already use — the
  video inside the request (made smaller here past `OPENROUTER_VIDEO_MAX_MB`, 15: 480 lines, 10 frames a second), a
  YouTube link as it is, the cost as OpenRouter reports it (`google/gemini-3.5-flash-lite`, the same price;
  `OPENROUTER_VIDEO_MODEL` for another; a client's 100-second reel: $0.006, 29 s). For a video `watch_video` cannot download (YouTube often
  blocks servers: a YouTube link goes to Gemini as it is) or a long one to summarise. It returns the hook, the scenes
  with times, the sound, the offer and the call to action with their second, the rhythm, strengths, weaknesses, what to
  borrow and the answer to a question. Gemini 3.5 Flash-Lite by default (`GEMINI_VIDEO_MODEL`): $0.30 per million input
  tokens (video included) and $2.50 per million output, about 263 tokens a second of video, so about a cent a minute
  (ai.google.dev/gemini-api/docs/pricing, checked 2026-11-05); at most `GEMINI_VIDEO_DAILY_LIMIT` videos a day (50) of
  `GEMINI_VIDEO_MAX_SECONDS` (600).

| Source | How it is got |
|---|---|
| Our own Instagram post or reel (link or media id; `brand=` with several accounts) | Meta's Graph API gives its files (`media_url`, a carousel's slides too) |
| A file in the company's `videos/` folder | as it is |
| A picture, a screenshot or a video someone sent in the chat (its file name, kept in `video/inbox/`) | as it is: a picture comes back as one picture (a big one as a smaller JPEG, at most 2000 px), without the colour strip |
| Another account's Instagram post or reel (a competitor's), a YouTube or TikTok video | Meta's API does not give them. Only where the company set `VIDEO_YTDLP=on`: yt-dlp downloads it (up to 720p; a carousel's pictures and videos), the answer says `via: yt-dlp`. Off by default: those sites' terms forbid automated downloading, so it is the company's own choice and risk. Many come only to a signed-in session: `VIDEO_YTDLP_COOKIES` names a cookies file (Netscape format) the company exported itself and put in its folder (e.g. `secrets/instagram-cookies.txt`); nothing here ever signs in, and the file is never shown. The links come from `social:competitor_posts`; a person may also save an ad into `videos/` |

**The page for the agents** (capability `brand_page`, connector `marketing-page`, the platform's own data, real by
default): `brand_page:brand_page(brand)` gives an agent what Marketing → Analytics shows for a brand — the copy's date
(`as_of`; older than 26 hours reaches the model with a note to say so), followers and 30 days ago, reach and views,
reach by day, every post of the last 30 days with its numbers and caption (read from `marketing_posts` itself: the page
shows no table of them), the stories of the last 30 days as kept, the audience, months, competitors, ads and the people
who came; without a brand, every brand's headline numbers. It reads the company's own database, never Meta, and never
a Direct message. SMM, the analyst, the CMO, the copywriter and the targetologist have it; a content plan reads the real
account from it first, and when the live tools answer demo data the page's copy is the real account.

**What works on this account** (`brand_page:account_study(brand)`, `agentco/apps/marketing/study.py`). Instagram does
not publish how it ranks; what it gives each account shows in that account's own numbers. The marketing thread reads a
brand's history once a year back (`post_stats(days=365, limit=200)`, page by page; `marketing_sync` counts
`study_back`), then every post each hour, so the study learns again with every post kept. It compares the brand's kept
posts with each other by medians: the formats, weekdays, hours (company clock), topics and captions (length, hashtags,
a question to the reader) that reach more or fewer people than its usual post (`lift`; a group from 3 posts, a finding
from ±20 %), the signals the best-reaching third had more of than the weakest third (shares, saves, comments, likes per
100 reached, reel watch time: what Instagram answered with reach on this account), reach and posts month by month with
the followers gained, its best, most shared/saved and weakest posts, the posts the targetologist promoted with ads
through the platform (`ads:create_campaign` approvals that ran: `ApprovalManager.done_calls`) and the planner's
published posts (`planner_posts`, when a planner package keeps them), then plain findings, each with the numbers it
rests on; under 10 posts every finding is said to be a guess. SMM (the content planner), the CMO, the targetologist,
the analyst and the copywriter have it; SMM reads it before a content plan or a choice of when and what to post, the
targetologist before choosing a post to promote, and each plan is judged again by the next study.

**What works on this account** (`brand_page:account_study(brand)`, `agentco/apps/marketing/study.py`; the owner,
2026-11-16: «Instagram content planner … instagram alogirtmini o'rganib borsin o'sha account uchun qanday
ishlayotganini, iloji bo'richa boshida to'liq analiz qilib olsin»). Instagram does not publish how it ranks; what it
gives each account shows in that account's own numbers. The marketing thread reads a brand's history once a year back
(`post_stats(days=365, limit=200)`, page by page; `marketing_sync` counts `study_back`), then every post each hour,
so the study learns again with every post kept. It compares the brand's kept posts with each other by medians: the
formats, weekdays, hours (company clock), topics and captions (length, hashtags, a question to the reader) that
reach more or fewer people than its usual post (`lift`; a group from 3 posts, a finding from ±20 %), the signals the
best-reaching third had more of than the weakest third (shares, saves, comments, likes per 100 reached, reel watch
time: what Instagram answered with reach on this account), reach and posts month by month with the followers
gained, its best, most shared/saved and weakest posts, the posts the targetologist promoted with ads through the
platform (`ads:create_campaign` approvals that ran: `ApprovalManager.done_calls`) and the planner's published posts
(`planner_posts`), then plain findings, each with the numbers it rests on; under 10 posts every finding is said to
be a guess. SMM (the content planner), the CMO, the targetologist, the analyst and the copywriter have it; SMM reads
it before a content plan or a choice of when and what to post, the targetologist before choosing a post to promote,
and each plan is judged again by the next study.

**Competitors' posts, by the agents themselves.** In a competitor analysis (playbook topic `competitor-analysis`) the
analyst (and SMM) takes a competitor's posts with `social:competitor_posts` — each
with its type (reel, carousel, photo) and link, through Meta's business discovery (the company's Meta token; only
public business or creator accounts) — and watches the best 2–3 and the weakest one with `watch_video`: a reel as frames
with the editing measured, a carousel slide by slide (yt-dlp reads the post first, pictures included, then downloads
each video slide), a photo as it is; more than 6 pictures come six to a sheet, so a 20-slide carousel fits the 8
pictures of one answer. yt-dlp cannot list a profile's posts without a signed-in session, so the list always comes
from business discovery.

**Competitors feed a plan only where they close our weak spots.** Asked to watch the competitors' best videos for a
content plan, SMM watches their strongest 2–3 reels or carousels itself, but first writes down our own account's weak
spots (the formats, topics and first lines that reach or keep people least, what people ask in the comments that we
never posted about, gaps in the rhythm), and takes from the competitors only what closes one of them: our weak spot →
what they do and how it did → our own version. What closes none is left out; the plan stays built on our account
(about one idea in four at most from competitors), never a copy. The competitors come from the brand page (Marketing →
Connections → Brands) first, so nobody is asked for them twice; the analyst shapes its findings for SMM the same way.

**Pictures reach the model.** A tool may give the model pictures to look at: its answer's `_images`
(`{label, media_type, data}`, base64). The engine (`take_pictures`, `picture_blocks`) takes them out of the answer
before its text is made, at most 8 a call and about 4.5 MB, and puts them after the text with their labels; with the
API they are image blocks of the tool result, through the subscription the step goes to Claude Code as one
`stream-json` message with them (`llm._pictures`, a run's latest 12). They are never kept: not in the conversation, the
evidence of the answer or a log; the audit counts them (`pictures`). The masker cannot read a picture: a video's frames
reach the model as they are (docs/data-and-security.md). The seller desk's `look_at_picture` and `look_at_post` use the
same way (docs/seller-desk.md).

The connector is `video-watch` (company.yaml `connectors: video: {use: video-watch, mode: real}`): `watch_video` needs
no key, `study_video` needs `GEMINI_API_KEY` or `OPENROUTER_API_KEY`; in demo mode both answer the contract's demo, marked demo. A download stays
in a private temporary folder for 6 hours (a close look at a part does not download it again), then it is deleted.
That folder is each server user's own (`agentco-video-cache-<uid>` in the system's temp folder, mode 700): one another
user made (a command run as root) is never written into, and when even ours is not usable the process makes one of its
own, so watching never needs a permission set by hand on the server (a client, 2026-11-21 to 25: every
`watch_video` failed on «permission denied» in the one shared folder). A disk or folder error is answered as the
server's problem, not the video's. A
video's longest length is `VIDEO_MAX_SECONDS` (1800). The marketolog's Apify fallbacks were left out; yt-dlp, Pillow and
numpy must be in the runtime's packages (keep yt-dlp current, `pip install -U yt-dlp`, when Instagram changes).

## Metricool: the posting calendar and every network's numbers

Metricool is a social media planner a company may already use: one brand with its Instagram, Facebook, TikTok, YouTube,
LinkedIn, X, Threads, Bluesky, Pinterest and Google Business Profile. Its connector answers two capabilities:

- `planner` — `channels` (the networks connected there), `best_times` (the hours the brand's own audience is most
  active, per network, for the next days), `scheduled_posts` (what is already planned), `schedule_post` (one post on
  one or several networks at a day and hour of the company's clock) and `cancel_post`.
- `social` — the same questions as Instagram's, for any of the brand's networks (`network=tiktok`…): numbers, posts
  ranked by what people do with them, comments from Metricool's inbox (never their authors), competitors added in
  Metricool, and publishing now.

```yaml
connectors:
  social: {use: instagram, mode: real}     # Instagram's own API for the numbers and comments …
  planner: {use: metricool, mode: real}    # … and Metricool for the calendar (a company can mix them)
# or everything from Metricool:  social: {use: metricool, mode: real}   (planner then comes from it too)
```

A scheduled post is checked before anyone is asked (the networks are connected; Instagram, TikTok and YouTube have a
picture or video; a reel has a video; YouTube has a title; the text fits each network; the time is at least 10 minutes
ahead and at most a year), then the person approves exactly this:

```
🟡 Approval needed #21 — Zubayr:
Schedule a reel — Instagram (@brand), Facebook (Brand), 31.10.2026 19:00 (Asia/Tashkent): «Yangi menyu! #burger»
(20 characters). Media: 1 (https://…/v.mp4). Labelled as made with AI. Metricool publishes it by itself then.
```

Approving hands the media to Metricool (its own copy, so a generation's link that expires later still works) and
schedules the post; a time that passed while it waited is refused, nothing is scheduled. `ai_generated` labels the
picture or video as AI-made where the networks ask for it (Instagram, TikTok, YouTube). Pinterest posts need a board
chosen in Metricool, so they are scheduled there.

Connecting: Metricool's API comes with its Advanced and Custom plans. The web pages → **Connections** → Metricool:
`METRICOOL_USER_TOKEN` (Metricool → Account settings → API), `METRICOOL_USER_ID` and `METRICOOL_BLOG_ID` (the numbers after
`userId=` and `blogId=` in Metricool's address bar), optionally `METRICOOL_NETWORK` (the network read when an agent names
none; instagram by default). Then `./bin/agentco check metricool --real`. Built from Metricool's OpenAPI spec
(app.metricool.com/api/swagger.json) and the calls of Metricool's own MCP server, tested against a fake: not yet run
against a real account. `explore` reads the rest: Google Ads and TikTok Ads campaigns, stories, audience breakdowns.

## The playbook (`marketing-playbook`)

The method of a working marketing team — the owner's own marketolog team (six Hermes agents), rewritten for this
platform's tools and rules — as a library the agents read when the work needs it (`marketing-playbook:topics`, `read`,
`search`; nothing is added to every question):

- content: `content-plan`, `video-script`, `ai-video-prompt`, two lessons on AI-made reels and office walkthroughs;
- words: `content-copywriting`, `sales-copywriting`, and notes on Hopkins' *Scientific Advertising*, Schwartz'
  *Breakthrough Advertising* and Halbert's *Boron Letters* (in our words; the books themselves are not shipped);
- design: `design-idea`, `composition`, `typography`, `color`, `instagram-formats`, `static-ad-formats`, `image-prompt`,
  `image-models`, `text-layer` (the exact words, font and position written for whoever lays them out: AI never draws
  letters, logos or prices), `design-review`;
- numbers: `account-analysis`, `competitor-analysis`, `trend-research`, `ads-history`, `weekly-report`;
- ads: `ads-analysis` (the ads report read by the rules: target cost per result, enough data before deciding, stop /
  keep / change the creative / +20%, fatigue) and `ads-launch` (our post or a file as the ad, the goal, a radius around
  the shop, Advantage+, created paused, switched on only after approval).

A company's own facts (brand, audience, products, prices, red lines, what worked) are not in the playbook: they are its
knowledge documents (`knowledge/marketing/…`, found with `knowledge:search`). What was left out of marketolog on purpose:
Apify (reading other accounts, YouTube and the Ad Library by scraping), its SQLite notes (here:
`remember` / `recall`), one Telegram bot per agent and the Kanban board (here: one front, `delegate`, approvals), the
designer's Pillow text layer (here: a written spec), OpenAI models (here: Claude and Higgsfield).

## Not yet

- Publishing from a file the agent made (today: a public https link).
- (Done: finished videos made here, the video studio: clips from a long video, adverts from footage, talking videos;
  docs/video.md. And a photo or video sent in a chat kept for the targetologist's ad: "A video for an ad, sent in the
  chat", above.)
- (Done: answering Instagram Direct, Telegram and amoCRM customers, the lead forms' entries, and the page where staff
  read every chat and take a conversation over from the seller: the seller desk, docs/seller-desk.md.)
- Watching competitors' Instagram videos through Meta: its API does not give them (their numbers and captions it does;
  yt-dlp, above, where the company switched it on).
- (Done: Approve / Reject buttons in Telegram, next to /approve N.) Pictures and videos already arrive as themselves:
  the bot sends them as photos (an album for several) and videos; if Telegram cannot fetch a link, the bot uploads the
  file.
