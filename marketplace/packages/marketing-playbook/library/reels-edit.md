---
title: Reels edit rules (hook, structure, subtitles, sound, proof)
for: [montage, smm]
about: "Before an edit, a clip's notes or an edit plan: the first second and the five hooks that work, the 15–35 s structure, what keeps people watching, subtitles a silent viewer reads, loudness, what words may say, and the proof a video is ready."
source: "Bobur's montajor agent (github.com/Bobur2050/montajor-agent): skills/reels.md, skills/montaj.md, brend/uslub.md and rules/vazifa.md, without its brand, adapted to the video studio's cut_clip, ad_video and job_status"
---
# Reels edit rules

Who watches: a person on Instagram **with the sound off**, the phone in one hand, ready to swipe. Everything below
follows from that. The company's own customers (who they are, what hurts them) are in its brief; a hook is written for
that person's problem, not for the product.

## The first second

Words are on screen **from the first frame**. There is no "it gets interesting later": if the topic is not clear in
one second, the viewer is gone. Never open on a logo, a greeting or the company's name.

Five hooks that work in any trade (the type stays, the example is rewritten for the company):

| Type | Pattern | Example (rewrite it) |
|---|---|---|
| Cost | "You lost money doing X" | "Chose wrong — bought it again two months later" |
| Mistake | "Do this and it breaks" | "Use it this way and it is gone within a year" |
| Comparison | "Cheap and expensive — the difference" | "500 thousand and 2 million: the difference is these 3 things" |
| Number | a concrete measure + a question | "One pack covers 10 square metres. Did you count?" |
| Direct question | the step the viewer skipped | "Did you skip the very first step?" |

Hooks that never work: "Hello, today I will tell you…", "New arrivals at <brand>!", "We have everything".

In `cut_clip` notes the hook is "the hook's words" — give them as the exact line to put on screen.

## Structure (15–35 seconds)

```
0–1 s      hook: the problem or the number
1–3 s      why it matters (one sentence)
3–25 s     2–4 points: each a number + one exact fact
last 4 s   call to action: what to do + how to reach us
```

Three points is best; never more than four. A clip cut from a long video keeps this shape when the moment is chosen:
in `suggest_clips` prefer a moment that opens on a problem or a number and closes on an answer.

Longer pieces (from the story-craft topic): a 30 s advert = 0–6 s hook and trigger, 6–22 s two rising obstacles,
22–30 s the answer and the call; a 60 s reel = 0–8 s problem, 8–45 s three obstacles and a midpoint, 45–60 s climax
and offer.

## Keeping them watching

- Something on screen **changes every 2–3 seconds**: a number, a card, a picture, a stressed word, a shot size.
- Every element appears **on the word the speaker says** (in notes: "show the list card when he says 'three'"), never
  at random. An element tied to the last words of a sentence comes too late — tie it to an earlier word.
- Shot sizes in turn: close, medium, a wide "zoom-out" moment for a reveal. The studio already alternates them; ask
  for a change by its time.

## Subtitles

- Vertical (9:16, 4:5): one line, up to 18 characters, up to 4 words, large, capitals for the stressed words.
- Kept about 17% above the bottom edge: Instagram's buttons and caption cover the lowest part (the safe zones are in the
  instagram-formats topic).
- 16:9 teaching video: two lines, about 22 characters a line.
- Most people watch silent: a video without subtitles is not a video.
- Uzbek on screen is written with the real letters ʻ and ʼ (oʻ, gʻ, aʼlo), never the ASCII apostrophe. When you write
  the hook's words or a card's text in notes, write them that way.

## Sound

- Integrated loudness −14 LUFS for Instagram and TikTok (a 16:9 teaching video −16), true peak at most −1 dBTP.
  The studio levels a clip's own voice to this.
- Music under a voice stays low (about a fifth of the voice): it never covers a word. Only `ad_video` adds music;
  `cut_clip` keeps the speaker's sound.
- A teaching video for an older audience can be a little slower; a reel is not slowed.

## What the words on screen may say

- Prices, availability, sizes and technical figures: **only what the company confirmed** (its systems through a tool,
  or the person in this request). Not confirmed → "ask the seller", or leave the number out.
- Discounts, promotions, guarantees: only confirmed ones, never made up for the edit.
- Wholesale: "tell us the quantity, we will count it for you".
- The company's own forbidden topics are in its brief.
- A product the company does not sell is never advertised in its name.
- **Words, numbers and logos are never written by an image or video model**: models break letters. They go on top as the
  studio's cards and subtitles (in an AI video's prompt: "no text, no letters, no logos").

## The cover

The cover (the first frame people see in the grid) carries the hook's words. Check in the result that they are not cut
by the 4:5 grid crop.

## Ready only with proof

A finished `cut_clip` or `ad_video` answer carries `proof`, measured on the file itself: `seconds`, `width`×`height`,
`fps`, `lufs`, `true_peak`, `faststart`. Before saying a video is ready:

1. The size is the place's (reels/story/tiktok/shorts 1080×1920, post 1080×1350, youtube 1920×1080) and the length is
   what was planned.
2. Loudness is within −16…−12 LUFS and the true peak at most −1 (a value outside: say so, do not hide it).
3. `faststart` is true (otherwise Telegram shows it as a file, not a video).
4. When it matters (a first clip for a brand, a change asked twice), watch the result with `video:watch_video`: words
   not cut, ʻ and ʼ right, no empty frame before an element appears, subtitles inside the safe zone, nothing that is not
   the company's (another customer's name, a private phone).
5. Prices, sizes and promotions shown on screen were confirmed.

Say it in one line with the numbers, never "beautiful video":

> Ready: 28 s, 1080×1920, 30 fps, −14.1 LUFS. 2 AI videos, $0.36. Watch it and tell me what to change.

`proof` null means it could not be measured: say the video came and that it was not measured.

## Sending and publishing

The finished video goes to the person who asked. Sending it to anyone else or publishing it is a separate "yes" each
time (`social:publish_post` is approved by a person anyway). The caption is shown first, never posted by itself.

## Quick checklist

- Words on screen from the first frame; the hook is one of the five types and about the customer's problem?
- 2–4 points, one call to action at the end?
- A change every 2–3 s, each element on its word?
- Subtitles one line, ≤ 18 characters, above the bottom 17%; Uzbek letters right?
- No unconfirmed price, size, promotion or guarantee; no words asked of a model?
- `proof` read and said with its numbers?
