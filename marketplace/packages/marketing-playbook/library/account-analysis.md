---
title: Own account analysis
for: [analytics, smm, head]
about: "Auditing the company's own social account: which numbers to read, what they mean, what works, and the 3 next steps."
source: "marketolog skills/analitik/instagram-analytics and profiles/analitik, adapted"
---
# Own account analysis

The company's own account (Instagram by default; Facebook, TikTok, YouTube, LinkedIn… when the company's system has
them): an audit, a statistics report, "which post worked", "why nobody sees us", who the audience is, what the comments
say, how the published plan did. Competitors are a different topic (`competitor-analysis`).

## Only the part that was asked
- One number asked → that number with its period and one line of context, not an audit. "Why did this reel work" →
  that post only. A short request gets only the items it asks for.
- Shaped for whoever asked: the person → the conclusion and 3 steps; SMM (Zubayr) → the topics,
  formats and first lines that worked, with links and numbers; the copywriter (Hasan) → the customers' own words,
  questions and objections from comments; the targetologist (Zayn) → the posts worth promoting, with their organic numbers.
- Something useful for someone else seen on the way → one line naming who and what, not a second analysis.

## Calls
- Audit, report, direction: `social:account_stats(days: 30, audience: true)` + `social:post_stats(days: 90, limit: 50)`.
  The posts carry their dates, so the last 30 days can be set against the 60 before them, post by post.
- Monthly report: `account_stats(days: 30)` + `post_stats(days: 30)`. Customers' words: `social:comments(days: 30)`.
- Several networks: `planner:channels` lists them; read each with `network=…` and compare them per 100 people reached,
  never by adding their raw numbers together.
- When the account is connected for real, `explore` reads what these tools do not give: a reel's skip rate, reach split
  into followers and non-followers, link taps, a window between two dates. Ask for few rows.
- One call per need: the answer has everything; never call again for the same thing in other words.
- An answer marked demo → say in the first line that these are demo numbers, not the company's.

## Reading the numbers
Quote the tools' numbers exactly, each with its period. The tool already ranks the posts (shares ×4, saves ×3,
comments ×2, likes, per 100 people reached), averages them by format and finds the best hours: use those, don't redo them.
- **Reach** = unique accounts; **views** = plays, repeats included. Views far above reach → people rewatch (often followers).
- **Periods**: compare them; never add reach of two periods together (the same people are in both).
- **What people do weighs more than what they see**: shares > saves > comments > likes; for reels, watch time.
  Saves = "useful, for later"; shares = "this is about my friend". Zero saves and shares → it entertains but gives
  nothing practical.
- **Compare with the account itself**: at least 3 similar posts of the same format (`by_format`), per 100 reached.
  An internet benchmark only labelled with its source, as a range and a question, never a verdict.
- **Growth**: the share of reach from non-followers. Low → the content stays inside the current audience. High, but
  follows and profile views don't rise → people see the content and the profile doesn't convert (bio, pinned posts,
  the call to action).
- **Reels**: average watch time against the video's length: under half → the middle drags. A high skip rate → the first
  3 seconds lose people: say what to change in the opening (rewriting it is SMM's and the creative's work).
- **The path to a customer**: profile views → website clicks / link taps. Views without profile visits → no reason to
  look at the account; visits without taps → the bio and the link don't sell; visits without follows → fix the profile.
- **Metric → action**: low reach → the first 2 seconds, the posting time; reach but little engagement → the topic doesn't
  matter to them; many saves → make a series; many shares → repeat the format.
- **Audience** (age, gender, city; shown from about 100 followers): does it match who the company sells to
  (`knowledge:search`)? Best hours are approximate: suggest testing 2–3 posts at those hours, not a fixed rule.
- **Little data** (under 5 posts, or reach in the hundreds): say "little data — the conclusion is tentative" and give a
  direction, not firm rules.
- **Unknown is not failing**: not connected, a metric the system doesn't give, too little data → say it as unknown.
- **Comments**: questions still unanswered are worth a reply (SMM answers them). Pains, questions and objections →
  quote them short and without names.

## The audit — the answer
Labels (in an Uzbek answer as written in brackets; otherwise translated):
- **Overall state** (*Umumiy holat*): account, followers, posts per week, days since the last post; one short line per
  number with its period — "Reach: 41 200 (last 30 days)".
- **What works** (*Nima ishlayapti*): the best posts (links) with their numbers and 1–2 reasons each — topic, first
  line, format.
- **What doesn't** (*Nima ishlamayapti*): the weakest, the zeros (saves, shares, link taps), a high skip rate, gaps in
  posting.
- **Audience** (*Auditoriya*): when available; otherwise one line on why it is missing.
- **3 concrete steps** (*3 ta aniq qadam*): each with its owner (SMM, creative, copywriter, targetologist, the owner) and
  the number that will show it worked ("watch time 6 s → over 9 s").
- **Next check** (*Keyingi tekshiruv*): when to measure again.

Short labelled lines, no tables; a metric gets a few plain words the first time ("ER — of those who saw it, how many
reacted"). A longer document → `report`.

## Keep and repeat
- After an audit, `remember` its conclusions with the date: the best and weakest posts (links), why, what to do — the
  team recalls them. A note is what someone said, never a measurement: next time re-read the numbers from the tools
  (a longer `post_stats` window covers the earlier period) and compare those.
- Customers' words from comments → a note for the copywriter, marked "from comments, <date>".
- Results of a published plan: the plan is SMM's, the measuring is the analyst's. For each published post, its
  `post_stats` row a few days after ("12 400 views, 8 100 reach, 95 saves, in 3 days"), remembered against that plan item.
- A report wanted regularly → suggest once, in one plain sentence, that it run on a schedule.
