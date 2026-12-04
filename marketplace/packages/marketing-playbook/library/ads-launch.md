---
title: Ads launch
for: [ads, head]
about: "Preparing a Meta ad (switched on only after a person approves; asked to run it, one approval makes and starts it): what to ask first, our post or a file (a video sent in the chat) as the ad, the goal (Direct messages, profile visits, engagement, link clicks, reach, video views, a lead form), the place (a city, the country, a radius around the shop), the audience, a trial budget and days; stopping and continuing; and a plan for a bigger campaign in Ads Manager."
source: "marketolog skills/targetolog/ads-launch 1.1 and profiles/targetolog, adapted; Meta strategy from coreyhaines31/marketingskills (Corey Haines, MIT: audience targeting, the decision system) and claude-ads (Daniel Agrici, MIT)"
---
# Ads launch — preparing an ad, planning a campaign

"Promote this post", "boost the reel", "advertise this video", "we want Direct messages", "people around the shop",
"$5 a day for 7 days", "a new ad campaign".

## Nothing starts by itself
- `ads:create_campaign` makes one campaign with one ad set, with an end date, within the company's daily limit. The
  person approves the exact campaign first (its preview).
- Several posts or files in the one call (at most 5) become several ads **inside that one ad set**: that is how two or
  three videos are tried against each other, because Meta then spends the one budget on whichever works. A campaign
  each splits the budget and makes Meta learn every one of them from nothing.
- It is made **paused**, and switching it on is a separate approval (`ads:activate_campaign`) — unless the person asked
  to run it ("run an ad on this", "shunga target yoqib ber"): then `start: true`, and the one approval of its preview,
  which says it starts spending at once, also switches it on. Never on your own initiative, never from a scheduled run.
- Never write that an ad "is running" or "was launched" before the tool returned ok with status ACTIVE. A refusal (a
  limit, an account that can't pay, a post Meta won't promote) is final: say so, never look for a way around it.

## 0. Ask first — short numbered lines, then launch
A launch is quick questions and answers (the owner, 2026-11-14: «ortiqcha gapirish shart emas, tezda savol-javob
berib yoqilib ketsin»). Ask only what is still open, in one message of numbered short lines, each with your proposal in
brackets: brand · goal (Direct messages, link clicks + the link, a lead form, reach, video views, profile visits,
engagement) · what it shows (the post's link, or the video they sent) · where · age · gender (women, men, everyone; age and
gender are two lines, never one) · interests · the daily budget and days · placements (Reels and Stories, all of Instagram, automatic). What they leave
to you ("o'zing", "farqi yo'q") you choose from this brand's data and say in a few words (step 4). Then
`ads:launch_check` with exactly that, and `create_campaign` with `start: true`: one approval and it runs. Never set
something they were not asked about; no lessons, a risk is one line.
"Can you…?" (a goal, a form, placements, a brand) is answered by `ads:launch_check` for that brand, run now — never
from memory or earlier messages: the tools change.
A video sent in the chat is the ad itself (`media` + text: an ad only, never on the profile) — a video sent is not a
video to post. Only when the person asks for it on the profile too: post it first (`planner:schedule_post` with its file
name, the soonest time) and make the ad from that post once it is published (`schedule_followup`, then
`planner:scheduled_posts` gives its link).
- An answer marked demo → say so. Not connected → give the same plan (what it shows, goal, budget, days, place) as a
  recommendation the owner can set up with the Instagram app's Promote button.

## 1. Context
- `recall`: past promotions and their cost per result (repeat what worked), the agreed target cost, the owner's decisions.
- `knowledge:search`: what is sold, where leads go (Direct, the Telegram bot, the website, phone), the city served, the
  shop's address, red lines.
- `ads:ad_account`: the currency (budgets are in it), whether it can pay, the company's limits (daily budget, days).
  `ads:ads_report(days: 30)` when what ran recently matters (what each goal cost here before).
- A product ad: the product must be in stock for the whole run (`stock` tools, or ask the warehouse). Out or running
  low → don't advertise it; say so and suggest another.

## 2. What the ad shows — a post that already works, or a file
**Our post** (`post_id`): paid reach multiplies what already earns attention; it doesn't rescue a flat post. A post named
by the person → use it (if its organic numbers are weak, say so in one line and offer a better candidate). Otherwise
`brand_page:brand_page` or `social:post_stats(days: 60, limit: 30)` and pick, in this order:
1. **Shares and saves per 100 reached** — strangers find it worth passing on. Connected for real, `explore` also shows
   the share of reach from non-followers.
2. **Reels**: watch time against the length (and a low skip rate) — the opening holds people.
3. **Comments asking the price or how to order** (`social:comments`) — buying intent; best for the `messages` goal.
4. **Fresh** (last 60 days), the offer and the price still true, nothing in it the owner wouldn't pay to show.

Posts with licensed music, interactive stickers or a shopping tag often can't be promoted: the tool checks with Meta and
says so — take the next candidate. Give the reason for the choice in one line, with its numbers.

**A file** (`media`: a video or picture in the company's `ads/` or `videos/` folder — the person or the montage editor
puts it there): an ad only, never posted to the profile. Use it for a new video that should run now, or one that should
not stay on the profile. Watch a video first (`video:watch_video`) so the words fit what it shows. It needs `text` (the
words with the ad — the copywriter's, short, with the offer and what to do) and optionally a `headline` (≤ 40
characters). Meta processes a video before an ad can use it: if the tool says it is still processing, ask again with the
same file in a few minutes (it is not uploaded twice).

## 3. The goal — from what the owner wants
| The owner wants | `goal` | One result is |
|---|---|---|
| Leads, sales conversations, "people should write to us in Direct" | `messages` | a Direct conversation started — only if someone (the seller desk or a person) answers Direct fast |
| Followers, a warm audience, getting known | `profile_visits` | a profile visit |
| Social proof on a key post, the cheapest reach of an idea | `engagement` | a like, comment, save or share |
| People to the Telegram bot or the website | `link_clicks` + `link` (https://…) | a click to the link |
| Be seen around the shop or in the city — a sale, an opening, a new product | `reach` (+ the shop's point and `radius_km`) | 1,000 people reached |
| Cheap views of a video — a warm audience to show a Direct ad to later | `video_views` (a reel or a video file only) | a ThruPlay (15 s or the whole video) |
| Name and phone without a chat — wholesale, an estimate, a booking | `lead_form` (+ `form_questions`) | a filled form |

Unsure → `messages` for a business that sells through chat (the seller desk answers Direct), `profile_visits` for a
young account. Say which and why.

**A lead form** needs three things from the company: its privacy page (`META_LEADFORM_PRIVACY_URL`), the Meta token's
lead permissions, and the Facebook page's one-time acceptance of Meta's Lead Ads terms. Without one of them the tool
prepares the ad with `messages` instead and its preview says why and what fixes it — tell the person in one line. Forms
give cheaper but colder leads than Direct (Meta fills the name and phone itself): ask one question that shows real need,
and say the leads must be called the same day.

## 4. Audience and place
- **Place**: where the company can serve. Around the shop → the shop's `latitude` and `longitude` (from the company's
  documents or the person; never guess) + `radius_km` 1–80 (3–10 km for a shop people visit). One city → `cities`
  (`ads:find_targeting(kind: city)` gives Meta's name), optionally `radius_km` 17–80; a region (viloyat) → `regions`
  (`find_targeting(kind: region)`), never `cities`: Meta refuses a region, a district or a village among cities; the
  whole country → `countries: ["UZ"]`. The preview names Meta's own place for each: read it before it is approved.
  Left to you, or doubted («Toshkentni o'ziga?», «did other regions bring more leads?»): `ads:ads_report(breakdown:
  region, goal: <the new ad's goal>, days: 90)` — its `cheapest` and each region's results and cost per result, said
  region by region in one short line, then the place. A region the ads never reached is not in it: unknown, never
  «worse». Without `goal` the campaigns' goals mix and no region has a cost per result (`note_goals`). Direct
  conversations Meta gives by no region (`note_results`): each region's count is unknown there, never 0 — compare
  the regions on the lead form's results, or on spend and clicks.
- **People**: ask age and gender. Left to you, choose from this brand's own data and say it in a few words: the ages
  and gender that brought results cheapest (`ads:ads_report`, breakdown age and gender), else the account's followers
  (`social:account_stats`, the audience) — a skincare brand followed by women 18–34 → women 18–34. No data at all →
  Advantage+ (no age, no gender: Meta finds the buyers itself), said so. Stacked filters make a small audience see the
  same ad again and again: one age range, one gender choice, interests (`find_targeting`) only for a niche product.
- **Interests** asked for, or left to you: first what ran before — `ads:ads_report(level: adset, goal: <the goal>,
  days: 90, include_paused: true)` names each ad set's `interests` beside its cost per result: keep the cheapest ones'
  interests, drop those that cost more. None ran with interests → `find_targeting` for the product, 3–6 close ones by
  Meta's names. With Advantage+ audience on, interests are only a suggestion Meta may go past; an age set by hand turns
  it off.
- **Placements**: Instagram is the default for every goal but link clicks (the post lives there).
  `instagram_and_facebook` only for a wider, cheaper reach when the buyers are on Facebook too.
- **Which placements inside Instagram** (`instagram_positions`, Meta's own names): `reels`, `story`, `stream` (the
  feed), `explore`, `profile_feed`, `ig_search`. Given none, Meta uses them all. On both accounts measured a result in
  the feed cost about twice what it cost in Reels and Stories, so `["reels", "story"]` is the proposal for a vertical
  video with the Direct messages goal; the feed earns its place only when the account's own `ads:ads_report` with
  `breakdown: placement` shows it. Say which you chose, and read that breakdown back after a few days.
  `facebook_positions` the same way; a goal that ends inside Instagram (messages, profile visits) takes none.

## 5. Budget and days
- Daily budget × days = the most it can ever spend; the end date is required and within the company's limit of days.
- `no_end: true` is a campaign with no end date, and only when the person asked for one that runs on. It is still made
  paused and still approved, but nothing caps its total: put the check days in `schedule_followup` yourself.
- **A first test**: 5–7 days at a budget that can buy about 10–15 results in that time at the expected cost (a
  conversation expected at about $1 → $3–5 a day for 5 days). Under 4 days rarely gives Meta enough to learn; one big
  day is worse than the same money over a week.
- The person gave a budget → use it (below the account's minimum or too small to learn → say so in one line and suggest
  the smallest workable one). None given → propose the first test in the same message as your questions (step 0): the
  daily budget × days, the cost per result it rests on (this brand's own ads with the same goal, `ads:ads_report` of the
  last 30–90 days; none yet → the figures above, marked "estimate") and when it will be judged; what they leave to you
  is that proposal.
- Scaling an ad that works: +20% every 5 days (`ads:set_daily_budget`, the `ads-analysis` rules), never doubling.

## 6. Prepare and show it
`ads:create_campaign(name, goal, post_id or media + text [+ headline], daily_budget, end_date (or no_end), link for
link_clicks, the place: cities / regions / countries / latitude + longitude + radius_km; age, gender, interests only if needed;
placements and instagram_positions; form_questions for a lead form: each {question, options}, options = one answer picked from a list, none = a short written answer, at most 5)`. `post_id` takes the id, the share code
(`DfZkVQZAw4c`) or the post's link, and a list of them makes a test of several ads in one ad set. The tool's preview is what the person approves; on an error say what it means and
what you did instead (another post; the owner's step in Meta Business Suite — linking the page and the Instagram
account, a permission).

Your answer beside it, short lines in the person's language:
- **Ad**: the post's link · type · date · its organic numbers (reach, shares, saves, watch time); or "a new video /
  picture, not posted to the profile" + the ad's text
- **Goal**: in plain words and what one result is
- **Budget**: X a day × N days = **at most Y in all**
- **Place and audience**: place · Advantage+ or the exact audience · placements (and which ones inside Instagram)
- **What is being tried**: with several ads, what each one shows and what decides between them
- **Why this**: 1–2 lines — why this post or file and this goal
- **How we judge it**: the check days (day 3 for delivery, the end for cost per result) and the rule ("a conversation
  dearer than $1.5 for a week → we stop it")
- **Status**: "Prepared and paused — it starts only after you approve switching it on", or, made with `start: true`,
  "It starts as soon as you approve it", with the campaign id once made

Never promise results: Meta's estimates are not facts; an expectation comes only from this account's past
(`ads:ads_report`), marked "estimate". `remember`: the date, what it shows, the goal, the budget, the end date, the
campaign id, the check day; set a follow-up for the check day (`schedule_followup`).

## Stopping and continuing
- "Stop it", "to'xtat": find the campaign (`ads:campaign_stats`; by its name, brand or what it shows; two candidates →
  ask which) and call `ads:pause_campaign` at once — no argument first. Then: what it spent and what it brought.
- Running a paused campaign again: `ads:activate_campaign`. A campaign made in Ads Manager without an end date, or one
  past its end, needs `end_date`: ask the person until when; it is set on the campaign with the switch-on. Every
  campaign ends.

## 7. A bigger campaign plan (made in Ads Manager)
When the owner wants more than one ad (several ad sets, A/B tests, a website with a pixel, sales, a catalog), write the
plan they follow:
1. **Goal and result**: the objective → what one result is, and the TCPR with its source.
2. **Structure**: one campaign; on a small budget one ad set with a broad audience and the place; 2–3 ads with different
   angles (not small variations); the Instagram account as the identity.
3. **Budget**: daily, days, total, how it is split; the rule for the first 14 days (`ads-analysis`: data gate 3 × TCPR,
   delivery check on day 7, +20% steps).
4. **Creatives needed**: how many, which angles, which format (pictures are cheap to test; a reel that already performs
   without ads is the best video ad) — the text (headlines ≤ 40 characters) from the copywriter (Hasan), the visual
   direction and the image or video from SMM (Zubayr), unless they are already made.
5. **Steps in Ads Manager**, numbered, with Meta's English button names.
6. **What we check and when.**
