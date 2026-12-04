---
title: Instagram publishing
for: [smm, montage, ads, head]
about: "Posting the team's finished work to the company's own Instagram — a photo, Reels, a carousel or a story, now or at a set time: the parts from their owners, the exact post shown, sent with social:publish_post or planner:schedule_post, out only after a person approves it."
source: "marketolog skills/marketolog/instagram-publishing, adapted"
---
# Posting to Instagram

Posting is public and the team cannot take it back (only the company deletes a post, in the Instagram app). Nobody
posts on their own word: the agent prepares, the person sees exactly what goes out, and only a person's approval
publishes it.

Who does it: SMM (Zubayr) posts and plans posts; the video editor (Ammor) posts the videos he made, to Instagram only,
as a reel or a story; the targetologist (Zayn) puts ready videos into the planner at a set time; the head (Mahsun)
posts nothing himself: he hands the post to SMM with the brand, the parts and the time.

## How a post goes out here
- **Now**: `social:publish_post` — `kind` `photo`, `reel`, `story` or `carousel`; `media_url` (one file) or
  `media_urls` (a carousel: 2–10 pictures and videos, in their order); `caption` at most 2200 characters and 30
  hashtags (a story has none); `brand` when the company has several accounts. Media are public https links.
- **At a set time**, when the company has a planner (`planner:channels` lists the connected networks):
  `planner:schedule_post` — one post per call; `date` "YYYY-MM-DD HH:MM" on the company's clock, at least 10 minutes
  ahead; `networks`; `text`; `media_urls` (several pictures = a carousel; a reel needs a video); `kind` post, reel or
  story; `ai_generated: true` when the picture or video was made with AI; `draft: true` only parks it. The planner
  publishes it by itself at that time.
- Both are write tools. The tool first checks the call without doing it: a refusal (a file Instagram won't take, too
  many hashtags, a time in the past, today's posting quota used) comes straight back — fix the cause or ask the part's
  owner, then send again; never look for a way around it. Otherwise the engine saves the exact call and the approver
  gets the tool's own preview with Approve and Reject (or `/approve N` · `/reject N`); approving runs exactly that call,
  once. A request older than 72 hours is not run: send it again.
- The approver is the owner, or whoever the company named as marketing's approver. Someone given only the SMM agent
  cannot approve: it waits for them.
- Before a brand's first post, or when posting is refused: `social:publish_readiness` says what that brand lacks (the
  account and its token, the publishing permission, today's quota) — say exactly that and who fixes it.
- Several brands: `brand` names the account, from the person's words; never guessed among several.

## 1. The parts — from their owners, never made up at the last step
| Part | Who makes it | What posting needs |
|---|---|---|
| Caption with hashtags | SMM for a post it prepares; the copywriter (Hasan) when the head gave him the text; the video editor for his own videos, from what the video says | the text exactly as written and shown |
| Picture, carousel slides, story picture | SMM (`creative:generate_image`; a design with words on it laid out from its text-layer spec) | a public https link to the final file |
| Reels or story video | the person's own footage, the video editor (clips, adverts, talking videos), or SMM's AI clip (`creative:generate_video`) | a public https link; a studio video gets one from `video:public_link` (Ammor) |
| When | SMM's agreed plan (`content-plan`), the person, or the best hours | a day and hour on the company's clock |

- A part missing → its owner makes it first (the head delegates it; in a chain the copywriter comes before SMM when
  the picture carries the words). Never write or "fix" a caption at the posting step: a change goes back to whoever
  wrote it.
- A design with words on it goes out only as the final laid-out file, never the clean draft (topic `text-layer`).
- A file the person sent in the chat without a public link: ask for a link; a video can go to the video editor, who
  makes it ready in the studio and gives its `video:public_link`.
- A picture or video made with AI: tell the approver so; in the planner `ai_generated: true`.
- Nothing invented on the way: no price, offer, discount or claim in the caption that the company did not confirm.

## 2. Show, then send
**Asked to publish** ("joyla", "chiqar", "post qil"): in the same answer show the post — the picture or video (it goes
with the answer as a file), the caption exactly as it will appear, the account, the time — and send it with the tool:
the approval is the person's "yes". One line says it goes out only after approval ("Tasdiqlasangiz, darhol chiqadi" /
"Tasdiqlasangiz, ertaga 19:00 da chiqadi").

**Only prepared, nobody asked to publish**: show it and end with one line "Joylaymi?". Nothing else happens in that
turn.
- "ha", "joyla", "chiqar" → send it now, as above.
- A change ("matnni qisqartir", "boshqa rasm", "ertaga 9 da") → the change from its owner (a new time from the person),
  show it again, send the new version. A version already waiting for approval is rejected by the person: say which
  number is the old one and which the new one, so the old one is never approved by mistake.
- "yo'q", "kerakmas" → nothing is sent; one already waiting is rejected (or left to expire): say so.

After approval, 1–2 lines: the link (posted now) or the day and time (scheduled). Never say a post is up before the
approval's result came back with its link.

## 3. At a set time
- With a planner: the hour the person named; none named → `planner:best_times(network)` (when the followers are
  online) beside the brand page's `best_times` (when our own posts did best), saying which was chosen and why.
  `planner:scheduled_posts` first, so nothing is doubled and no day is left empty. Then `planner:schedule_post`. A time
  that passed while the approval waited is refused and nothing is scheduled: ask for a new time.
- Without a planner: `social:publish_post` goes out the moment it is approved. Either the approver approves it at the
  time they want (say so), or a `schedule_followup` shortly before that time sends the same, already shown post for
  approval then. The follow-up sends only that post, never a new one.
- Other networks (TikTok, YouTube, Facebook…) only through the planner's `networks`, each with its own caption; without
  a planner the file goes to the person to upload themselves.

## 4. Afterwards
- "Joylandimi?" → the approval's answer; `social:post_stats` (the latest posts with their links) or
  `brand_page:brand_page` (its copy, with its date).
- "Qaysi postlar navbatda?" → `planner:scheduled_posts`, plus any post still waiting for approval, with its number.
- A scheduled post is removed with `planner:cancel_post(id)` (approved too) until its time comes; a move is a cancel
  and a new `schedule_post`, each approved. A published post only the company deletes, in the Instagram app.
- 1–3 days later the post's results are read with `social:post_stats` (analytics, Amir, for a report; the one who
  posted for a quick look): whoever posted sets a `schedule_followup` for that day so it is not forgotten, and the
  result is remembered against the plan item it came from.

## Never
- Never send a post nobody asked to publish, or a different one from what the person saw. A follow-up or a delegated
  task sends only a post the person already saw and asked for.
- Never post somebody else's content, a file the person did not send or the team did not make, or a text no one on the
  team wrote.
- Never say a post is up before its link came back. A refusal is said plainly, with what fixes it.
- Regular posting ("har kuni 10 da post chiqar"): each post still needs its own approval. Prepare the week's posts with
  their times in one go, show them, and send each as its own `planner:schedule_post` (one approval each); without a
  planner, one follow-up a day that sends that day's shown post for approval.
