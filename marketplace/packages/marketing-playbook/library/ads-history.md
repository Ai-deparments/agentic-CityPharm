---
title: Ads history
for: [analytics, ads, head]
about: "What our own ads did over the months: results and cost per result by month, what worked, lessons for the next campaigns."
source: "marketolog skills/analitik/ads-history and profiles/analitik, adapted"
---
# Ads history — what our ads did over time

The longer view of the company's own ad account: what ran, results and cost per result month by month, which goal,
post, audience and placement worked, and what the next campaigns should learn from it. This only reads. Decisions on
the running ads — stop, keep, change, scale, pausing, budgets — are the targetologist's (Zayn) and follow `ads-analysis`.

## When
- "History of our ads", "how did ads do in the last 3 months", "which ad was our best", "how has the cost changed".
- Before a new campaign (the targetologist's launch, the copywriter's ad texts): which goal, creative and audience
  brought the cheapest results before.
- The ads part of a monthly report.

## Calls — read only; plan them, never loop
- `ads:ad_account` — the currency, the status, the company's limits.
- `ads:campaign_stats(days: 30)` — the last 30 days, campaign by campaign, paused ones included: spend, results, cost per
  result, CTR, frequency, warnings.
- Earlier months: `campaign_stats(days: 60)` and `(days: 90)` (90 is the most). Spend and results add up, so the 30 days
  before = the 60-day figure minus the 30-day one; state both figures you subtracted. Reach and frequency don't add up:
  never subtract them.
- When the ad account is connected for real, `explore` (capability `ads`, endpoint `insights`) gives exact months
  (`time_increment: monthly`, or a `time_range`), rows per ad (`level: ad` — which creative worked) and breakdowns
  (`age`, `gender`, `region`, `publisher_platform` — which audience and placement). One call per question, few rows.
  The endpoint `activity` shows what was switched on, off or rebudgeted, and when.
- When the company's social system is Metricool, its read-only ads report also covers Google and TikTok campaigns
  (`explore`, capability `social`, `ads_campaigns`).
- An answer marked demo → say so in the first line. Not connected → say so, then work from what the person shares
  (numbers from Ads Manager, an export) and from the targetologist's notes (`recall`), which tell what was decided —
  not numbers.

## Reading it
- Quote the tool's numbers as they come (spend, results, cost per result, CTR, frequency); months are compared, never
  merged into one cost per result.
- Like with like: a result is what the campaign's goal buys — a link click, an engagement, a lead, a conversation. A
  cost per click never stands next to a cost per engagement as if they were the same: one goal at a time.
- The target cost per result (TCPR), when the targetologist or the owner set one, is the line every month is measured
  against; none → compare the months with each other.
- Little data (a few results a month) → "little data — the conclusion is tentative".
- Meta counts results by its own attribution (7-day click / 1-day view): its numbers usually run higher than real
  sales. Say so once; when sales numbers exist (`pos:sales_summary` for the same dates), show them side by side, never
  added together.
- Benchmarks only as labelled ranges, rules of thumb, never as a verdict; the account's own months come first.

## The answer
Labels (in an Uzbek answer as written in brackets; otherwise translated):
- **Periods** (*Davrlar*): one line per month, one goal at a time — "September: spent $60, 400 link clicks, $0.15 each;
  CTR 1.1% (of those who saw it, how many clicked)". No table.
- **What worked** (*Nima ishlagan*): the best campaigns or ads by cost per result — goal, post or creative, audience —
  with their numbers.
- **What didn't** (*Nima ishlamagan*): money spent with few or no results, rising costs, fatigue that came back.
- **Lessons** (*Saboqlar*): 3 lessons for the next campaigns (goal, creative, audience, budget), each with the numbers
  behind it.
- **3 concrete steps** (*3 ta aniq qadam*): each with its owner (the targetologist for the account; the copywriter and
  the creative for new ads) — and the **next check** (*Keyingi tekshiruv*).

A long history → `report`. Every number with its period and currency.

## Keep and hand off
- `remember` the lessons with their dates ("Ads history to <date>: promoting the behind-the-scenes reel to the Telegram
  bot gave the cheapest clicks three months running") — recall them next time to know what was concluded, then re-read
  the numbers from the tools.
- The targetologist's own notes (decisions, the agreed target) are theirs: read them, don't rewrite them.
- A change to running ads → tell the targetologist (or the head, Mahsun) what and why, with the numbers; new creatives →
  the copywriter (Hasan) and SMM (Zubayr).
