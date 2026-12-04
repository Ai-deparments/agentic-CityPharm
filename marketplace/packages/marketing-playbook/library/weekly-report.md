---
title: Weekly report
for: [analytics, head]
about: "The weekly (or monthly) marketing report: sales, the account, competitors and ads in one short answer with 3 actions."
source: "marketolog skills/analitik/weekly-report and profiles/analitik, adapted"
---
# The weekly marketing report

One short report that puts the parts together. Each part follows its own topic (`account-analysis`,
`competitor-analysis`, `ads-history`, `ads-analysis`); this one decides how much of each and the order. The whole report
fits on a phone screen or two.

## The parts, in this order
1. **Business** (*Biznes*) — `pos:sales_summary` for the last 7 days and the 7 before (`date_from`, `date_to`): revenue,
   receipts, the change in plain words. No sales system → one line.
2. **Funnel** (*Voronka*) — `social:account_stats(days: 7)`: reach, profile views, website clicks, follows; ad clicks and
   results from `ads:campaign_stats(days: 7)`. Last week: `social:post_stats(days: 14)` — the posts carry their dates, so
   this week's posts are set against last week's per 100 people reached; or `explore` with exact dates when the account
   is connected for real. Several networks (`planner:channels`) → each one separately, never added together.
3. **Creative** (*Kreativ*) — the top 3 and bottom 3 posts of the week (`post_stats` ranks them), with links and why in
   one line each.
4. **Competitors** (*Raqobatchilar*) — what analytics (Amir) noted since the last report (`recall`, dated). No new
   research unless the request names it. Nothing new → one line saying how old the latest note is.
5. **Ads** (*Reklama*) — `ads:campaign_stats(days: 7)`: spend, results and cost per result by goal; the week before =
   `campaign_stats(days: 14)` minus this week (spend and results add up; frequency and reach do not). The
   targetologist's verdicts (Zayn's notes, `recall`), quoted with their date. Never your own stop / keep / scale verdict:
   those are the targetologist's.
6. **3 actions this week** (*Shu hafta 3 ta ish*) — each with its owner (SMM, creative, copywriter, targetologist, the
   owner) and the number that will show it worked.
7. **Next report** (*Keyingi hisobot*) — the date.

The monthly report has the same parts over 30 days (`account_stats` reads at most 30 days; `post_stats` and
`campaign_stats` reach 90 for the comparison).

## Rules
- Every number from a tool, quoted as given, with its period and currency; demo data said to be demo in the first line.
- A note (`recall`) tells what was concluded or decided; a number in the report is read from a tool now.
- A part with no data is one line, not a section.
- Short lines, no tables: numbers as "Reach: 41 200 → 52 300 (last week → this week)"; a metric gets a few plain words
  the first time.
- Compare with the company's own previous period, not with internet benchmarks; a benchmark only as a labelled range.
- Unknown is not failing: not connected, too little data → said as unknown.

## The scheduled run
The weekly run has nobody to ask: don't ask and don't wait. Use the most likely defaults, start with one line of
assumptions (Uzbek: "*Taxminlar:* …"), and send the report to the owner (`notify`). A scheduled report changes nothing.

## Keep
- `remember` the week's conclusions and the 3 actions with the date, so next week's report checks whether they were
  done and what moved.
- A longer document asked for → `report`.
- Asked for once and not yet regular → suggest once, in one plain sentence, that it run every week on a schedule.
