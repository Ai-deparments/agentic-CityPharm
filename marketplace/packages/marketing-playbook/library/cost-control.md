---
title: Credits, quotes and approvals
for: [montage]
about: "What each generation costs, how to quote it, the ceiling that refuses a call, and the rule about spending without a yes."
source: "estimate_video_cost / estimate_image_cost on a live account, 2026-11-30; the connector's own limit code."
---
# Credits, quotes and approvals

Higgsfield runs on plan credits. They do not come back, they are shared with anything else signed into the same
account, and a wrong generation costs exactly as much as a right one.

## The prices that matter

Video, per second:

| Model | 5 s | 6 s | 9 s |
|-------|-----|-----|-----|
| `magi_2` (1080p, face + voice) | 12.5 | 15 | 22.5 |
| `seedance_2_5` 480p | 15 | 18 | 27 |
| `seedance_2_5` 720p | 35 | 42 | 63 |
| `sync_so` lip-sync | 18 | 21.6 | 32.4 |

Images: `gpt_image_2_6` 0.75, `gpt_image_2_5` 0.25.

`magi_2` is the cheapest route to a talking video, and it is always 1080p. The old
"Seedance 720p + Sync Lipsync" pairing came to about 74 credits for nine seconds; `magi_2` does the same for 22.5.

## Always quote first

```
creative:get_cost(kind="video", model="magi_2", seconds=6)
```

Say the number to the owner before the call that spends it. Not "about fifteen" — fifteen. The approval shows the price
again; it is not a reason to skip saying it.

A quote costs nothing and makes no job. There is no reason to skip it, including being in a hurry.

## The ceiling

The company's limit for one generation (Connections → Higgsfield, "Most credits for one generation", 50 unless changed)
refuses anything above it before the request leaves. The refusal names the limit: do not retry — either shorten the clip
or tell the owner where the limit is raised. At 2.5 credits a second, 50 credits is a 20-second clip.

## The approval rule

**No credit is spent on something the owner has not approved.** 144 credits once went on a video made from an
unapproved picture, and the result was thrown away.

So:

1. Show the text. Wait.
2. Make the voice (its approval shows the exact words). Say its length and the price that follows. Wait.
3. Generate.

"Wait" means wait. Not "I will assume yes because they are busy."

## Watching the balance

Read the balance (`creative:balance`) when you start a job and again when you finish. If it moved by more than what you spent, say so in
the same message as the result. Credits leaking from a shared account look exactly like nothing at all until someone
compares two numbers.

Rough arithmetic worth keeping in mind: a 1000-credit plan is about 66 six-second talking clips, or about 44 if
every one of them is remade once.

## Spending less without losing quality

Measured on a finished 11-second clip: the video 27.5 and the lip fix 33.8, together **61.3 credits**. The lip fix is the
larger half and runs only when the mouth did not follow the recording. So:

1. **Every second costs about 5.8 credits** when the lip fix runs. Eight seconds instead of eleven saves about 17: cut
   words, never the pace.
2. **The silence at the end is cut by itself**, and **the exact words go into the prompt** by themselves, so the lip fix is
   needed less often.
3. **Approve the text before the voice.** A remade clip costs the whole price again; a corrected sentence costs nothing.
4. **Gestures and a few steps cost nothing extra.** The price is per second, not per movement.

Never cut to save credits: the character sheet, and the lip fix when the voice did not match. A clip whose mouth does not
follow the voice is not a cheaper clip, it is a wasted one.

A film names two numbers: the shots, and the most it may cost with lip fixes and retries. Nothing goes above the second
one, and the company's limit for one film refuses before anything is asked (`film`).

## What is free

Quotes, the balance, `generation_status`, `generations`, reading the list of voices and recordings. The check of a finished
clip costs a fraction of a cent (Gemini looks at three frames); it is never skipped to save it.
