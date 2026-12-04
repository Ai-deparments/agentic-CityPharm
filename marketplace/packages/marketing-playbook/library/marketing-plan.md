---
title: Marketing plan
for: [head, analytics, smm, ads]
about: "A marketing plan driven by sales, money and the market: what to promote and why, which posts and which ads, at what budget; the head's chain (analytics, then SMM, then ads) merged into one plan the owner approves. Read for 'what shall we advertise', a weekly or monthly marketing plan, or how much to spend on ads."
source: "marketolog skills/marketolog/marketing-plan, adapted"
---
# Marketing plan — what to promote, when, and with how much

For "nimani reklama qilamiz?", "haftalik / oylik marketing reja", "kam sotilayotganlarni qanday sotamiz", "tovarlar
bo'yicha kontent reja", "reklamaga qancha ajratamiz", and the weekly run the owner asked for. The plan starts from what
the business needs to sell and can afford — not from what is easy to post.

The head of marketing (Mahsun) runs it: each step goes to one agent with an exact task (`builtin:delegate`), the parts
come back to the head, and the head merges them into one plan for the owner. The plan is advice: it publishes nothing
and spends nothing.

## 0. Before the chain
- `recall`: the last plan and how it did, the owner's decisions (ad money per month or a share of profit, products
  never advertised, red lines), the competitor list. A plan for the period exists → continue or change it, never
  write a new one from zero.
- `planner:scheduled_posts` (when the company has a planner): what is already planned for the period. The plan fills
  around it and never doubles it.
- Ask the person, in **one** message, only what changes the plan and no tool gives: the period (default: the coming
  week), whether there is ad money and how much (or "suggest one"), new arrivals ("yangi keldi"), and — when the sales
  system gives no stock — which products they have plenty of and which are running out.
- Nobody to ask (a follow-up run): the most likely defaults, and the answer starts with one line "*Taxminlar:* …".
- Several brands: one plan per brand, the brand named in every task; never guessed among several.

## 1. The chain
Steps 1 and 2 can run at the same time (several delegations in one reply work in parallel); step 3 waits for 1 (and
2), step 4 for 1 and 3. What one step found goes into the next step's task in the head's words: the agents do not see
each other's results otherwise.

1. **Analytics (Amir) — what to promote, what not, and the money.** Only he has `pos:product_sales` (per product:
   units sold and returned, net sales, gross profit, and stock left where the sales system has it) and
   `pos:customer_purchases`; `pos:sales_summary` gives the overall trend. Read the period before the plan against the
   one before it:
   - **Candidates** (3–7), each with its reason in numbers:
     - *slow or overstocked* — sales fell against the previous period, or the stock left covers many weeks at the
       current pace (stock left ÷ units sold a week): money frozen in stock;
     - *best sellers* — the top by units and by gross profit: advertising what people already buy multiplies it;
     - *new* — what the person named as new, or products whose first sales fall in this period (said as likely);
     - *bought together or bought again* — from `pos:customer_purchases`, as products and counts, never a customer's
       name or phone.
   - **Don't advertise**: stock that will not last the plan's days at the current pace, none left, a product the
     person said is out or ending, a product sold at a loss (gross profit at or below zero). When the sales system
     gives no stock, this list comes only from the person: never guessed, never invented.
   - **The money**: the period's gross profit (all, and the candidates'), what ads spent in the same period
     (`ads:campaign_stats` or `ads:ads_report`), the ad account's currency and the company's daily limit
     (`ads:ad_account`). The suggested ad budget for the plan's period is the owner's agreed amount or share (recall);
     none agreed → a proposal, labelled as one, saying what it is a share of. Tie it to sales: the extra units that pay
     for it = the budget ÷ the gross profit per unit.
   - An answer marked demo → say so; the plan built on it is a draft.
2. **Analytics (Amir) — the competitors, against our base** (topic `competitor-analysis`; our own account:
   `account-analysis`). The competitors from `brand_page:brand_page(brand)`, else recall; `social:competitor_posts`,
   their strongest 2–3 posts watched with `video:watch_video`. Set against step 1's candidates: which of those
   products (or the same category) the competitors push, at what price and offer as their posts show it, which formats
   work for them, and which work for us (`social:post_stats`, the brand page). Keep only the 2–3 findings that change
   the plan. No competitor list and none named → the head asks once, or the plan goes without this step and says so in
   one line. Competitors' names never go into our posts or ads.
3. **SMM (Zubayr) — the content plan around the candidates** (topic `content-plan`): which product on which day, the
   format (Reels, carousel, story), the idea and the opening line, the "yangi keldi" items; nothing for the
   don't-advertise list. Built around products does not mean every post sells: teaching, the product in use and behind
   the scenes keep their share, at most 2 selling posts a week unless the owner asks for more. The plan continues the
   account's series and what is already planned. Nothing goes into the planner before the plan is agreed.
4. **Targetologist (Zayn) — which posts to boost** (topic `ads-launch`): which planned posts carry a candidate, or
   which existing post already works without ads for it (`social:post_stats`, shares and saves per 100 reached); for
   each, the goal, daily budget × days = the total, the place — **within step 1's suggested budget** and the company's
   daily limit. A recommendation only: no campaign is created in this chain. `ads:create_campaign` comes after the
   owner approves the plan, as its own step, and is approved again there.
5. **The head — the merged plan** (below). First check that the parts agree: the same products, the same
   don't-advertise list, every boosted post inside the content plan, the boosts inside the budget. A contradiction goes
   back to its owner with concrete notes, never to the person.

A smaller ask uses a part of it:
- "nimani reklama qilaylik?" → step 1 (+ 4);
- "tovarlar bo'yicha kontent reja" → 1 → 3;
- "raqobatchilar bizning tovarlarni qanday sotyapti?" → 1 → 2;
- "reklamaga qancha ajratamiz?" → 1 (the money) → 4.

## 2. The merged plan — one answer
For the person on a phone, in their language; in an Uzbek answer the labels as written here:
- **Nimani va nega** (what and why) — 3–7 products, each with its reason in plain words and one number ("omborda 20
  haftalik zaxira", "eng ko'p foyda keltirgan"), and the don't-advertise list in one line.
- **Raqobatchilar** (competitors) — 2–3 findings that change the plan: their price or offer on the same products, what
  works for them. Left out when they were not read, with one line why.
- **Reja** (the plan) — by day: product, format, idea; which posts get a boost.
- **Pul** (money) — the suggested ad budget for the period and why (the share of gross profit, what ads spent before,
  the daily limit), and the extra sales that pay for it; a discount or a price change only as a suggestion for the
  owner, never put into a post before they confirm it.
- **Keyingi qadam** (next step) — one line: "Rejani tasdiqlasangiz, birinchi postlar matni va rasmini tayyorlaymiz."

Numbers only from tools, each with its period; demo said to be demo. Sales are in the sales system's currency and ads
in the ad account's: never added together, never converted without a rate the person gave. No headings beyond these
labels, no tables unless asked; a longer document wanted → `report`.

Nothing is published, scheduled or spent from the plan itself.

## 3. After the owner approves it
- `remember` the agreed plan in short: brand, period, the products and why, the don't-advertise list, the budget, the
  boosts. The team recalls it instead of writing it again.
- Then the usual chains, each its own step: the texts (the copywriter, Hasan; SMM's own captions), the pictures (SMM),
  videos (the video editor, Ammor), posting and the planner (topic `instagram-publishing`), the boosts (topic
  `ads-launch`). Every post and every money change is sent to a person by its tool: the engine saves the exact call,
  and only a person's approval runs it.
- A change ("bu tovar tugadi", "byudjet kamroq bo'lsin") → change only that part and say what follows from it (a post
  dropped, a boost smaller or gone).
- At the period's end the next plan starts from how this one did: the promoted products' sales against before (step 1
  again), the posts' `social:post_stats`, the ads' `ads:ads_report`, written as "changed by results: …". `remember`
  the lesson with its date: what moved sales and what did not.

## 4. Weekly
Asked to repeat it ("har dushanba reja yubor"): the head sets a `schedule_followup` for the next Monday morning on the
company's clock, whose task says: make the marketing plan for the coming week by the playbook topic `marketing-plan`,
in the person's language, send it to the owner with `notify`, and set the same follow-up for the Monday after. A
follow-up run has nobody to ask: defaults and a "Taxminlar:" line. It never publishes, never schedules a post and never
prepares or changes an ad: those wait for the owner's yes to that week's plan.
