---
title: Reels from the company's own footage
for: [montage, smm]
about: "Making a Reels from the company's own clips and photos: which studio tool fits the material, what it cannot do and what to ask for instead, the format (walkthrough, fast cut, process and result, talking head), what goes first, the brief and notes for video:ad_video or video:cut_clip, words on screen, and a script the editor can follow."
source: "marketolog skills/montajchi/reels-assembly, adapted to the video studio"
---
# Reels from the company's own footage

You edit **the company's real material**: the owner films and photographs, you make the finished video. Never take
music, photos or clips from the internet; missing material is asked for, never invented. The general craft (the five
hooks, 15–35 s, subtitles, the proof) is in `reels-edit`; a reel with a plot in `story-craft`.

## 1. Which tool fits the material

The studio edits video, built either on what is said or on what is shown:

| The material | The way |
|---|---|
| clips where someone speaks (the founder explains, walks through a place) | `video:open_source` with `parts` in order, then `video:cut_clip` from 0 to its length: the joined video is the edit (up to 3 minutes, no `video:suggest_clips`) |
| clips where nobody speaks (the shop, a delivery day, a process) | `video:open_source` with `parts`, then `video:ad_video` with a brief: it looks at the footage, writes the words from what it shows and what was asked, picks the moments, adds cards and music made for it |
| one photo to bring to life | `video:photo_video` (2–30 s, a video of its own); a product photo first through `video:product_shot` |
| AI shots between the footage | Higgsfield clips (`creative:generate_video`, topics `ai-video-models` and `camera-realism`), their links in `parts` with the company's clips, then `video:ad_video` |

What it cannot do — say it plainly when asked, with the way instead:
- **Stills inside an edit.** `video:open_source` takes videos only. Bring the one or two strongest photos to life with
  `video:photo_video` as videos of their own, or ask for 3–6 s phone clips of the same things.
- **The company's own clips laid over a speaker's voice** (a talking head with real B-roll). `video:cut_clip` cuts in its
  cards and, when asked, AI videos; never other footage. Joined parts play one after another, not over each other.
- **A separate voice recording over silent footage.** The ways: the person says it to the camera (then `video:cut_clip`),
  `video:ad_video` with `voice: true` (a ready-made woman's voice reads it, only when they ask for a voice), or a talking
  video from their photo (`talking-reels`).
- **The company's own music file.** `video:ad_video` makes music for each advert; `video:cut_clip` has none.

## 2. Collect, then never block

- The material: files sent in this chat or put on the server, or links to files; `video:library` lists what was sent.
  With many files, choose by meaning; for `video:cut_clip` the order in `parts` is the order they play.
- **The script.** If Zubayr (SMM) wrote one for this video (Mahsun handed it on, or it is in the conversation), follow
  it: its order, its words, its first shot. No script and the request is more than "join these": a short plan in your
  answer (what goes first, what each part says); a full script is Zubayr's work (`video-script`). For
  `video:ad_video` the studio writes the words itself from the footage and the brief.
- **Never block on material.** Make the video from what came: few clips → a shorter video from the best moments; a
  long speech → its best 20–40 s. Advice on better material comes after the delivered video, in one or two lines (a
  closer shot of the product, the result filmed in daylight, five seconds of the person saying the hook).
- A source that is already a finished Reels has words burnt into the picture (titles, subtitles, name labels): new
  words on top would double them. Use a part without them, or ask for the original footage; say so in one line.
- Someone else's footage: ask once whether the company may use it.

## 3. Pick the format first

What already worked for this company comes before any lesson: `social:post_stats` → its reels with the most shares and
saves per 100 reached; watch the best one or two with `video:watch_video` (topic `video-analysis`) and reuse their
format; `recall montajdars` for what the company corrected or liked. The formats below are the fallback; name the one
you chose in your answer.

- **Walkthrough** (someone shows a place or an object; 30–45 s): 0–3 s the face and the problem or the result first,
  then where we are → the place, wide → 2–4 details, one short text each → how it works, the result → the last 4 s the
  next step and the call. Shots 2–4 s, the place's own sound kept. Built on speech: `video:cut_clip`. The whole lesson:
  `lesson-office-walkthrough`.
- **Fast-cut montage** (an opening, a delivery day, the warehouse, "where we are"; 20–45 s): cuts of 0.5–1 s on the
  music's beat, opening on the widest or most surprising shot, no voice, one or two texts. `video:ad_video`, with that
  rhythm in the brief.
- **Process and result** (how something is done): the process 3–5 s, the result full screen 1.5–2 s, back to the
  process; repeat; the result is the last picture before the call. `video:ad_video`; with someone explaining,
  `video:cut_clip`. The pattern in action: `lesson-ai-content-reels`.
- **Talking head** (an expert explains): the voice carries it; the studio's cards and shot sizes change something every
  2–3 s, and AI videos when asked. `video:cut_clip`, as in `podcast-clips`.

The hook for all of them is one of the five in `reels-edit`: never a greeting, a logo or "today I will tell you".

## 4. Order, timing, and steering the advert

- **The first picture is the strongest** (the product in use, the result, a face); never a logo or a blank wall.
- A shot 1.5–3 s (2–2.5 s is the rhythm of most Reels); a clip 2–6 s unless its sound or action needs more; the same
  shot never twice.
- Length: 15–45 s for a product or a promotion; up to 60 s for a story or a how-to (`video:ad_video` takes 5–60 s;
  `seconds` empty = up to 30).
- With speech, the pictures follow what is said.
- `video:ad_video` cuts from the footage itself; you steer it. The `brief`: what the person asked, in their own words,
  with the product, the company and every fact they gave; never rewritten, never a guess at what a word means (the
  footage decides). `ai_videos`: the number they said, 2 if they asked for AI videos without one, 0 if they did not ask.
  After the first version, `notes` in clear English with times ("open on the finished room at 0:42 of the footage, not
  on the sign"; "1-second cuts on the beat for the first 5 seconds"). One goal per round, at most two rounds of your
  own.
- Its answer says what it took the product to be (`product`): tell the person in one line, so they can correct it.
  With `voice: true`, give what she says (`said`) in one line too; a change of her words is `video:ad_video` with notes.

## 5. Words on screen

- The company's look (its account, its last card) comes from its brand settings by itself, when it has them; never
  imitate it with words on screen.
- The hook: the video's promise, its core in 1–3 words, readable from the first frame.
- A word on a shot is a small tag of 1–3 key words: never a numbered list, never a sentence. A Reels, not a
  presentation.
- Never a number, price or offer that the person, the script or a tool did not give (`reels-edit` → What the words on
  screen may say).
- One call at the end, in the video's language: save (a how-to or a list), share, comment a word, or follow. A call
  that collects comments names a word and a concrete promise the company keeps ("Comment PRICE and we will send the
  list").

## 6. Check and deliver

The result comes by itself → its proof (`reels-edit`) → watch it with `video:watch_video` when it matters (the first
video for a brand, a change asked twice). For another place, the same call again with the new `place`: the same edit
and pictures.

Your answer: the format chosen → the length and the proof → the parts in order in one line ("clip 1 → clip 3 → AI shot
→ clip 2") → the hook → the music and voice used → what it took the product to be → what it cost → what is missing, if
anything (a better shot, a price to confirm). The caption is the one `video:ad_video` gave, or written from
`video:job_status`'s `said`. A correction that should last → a `montajdars:` lesson. Publishing only when asked, through
`social:publish_post`, which a person approves.

## For Zubayr (SMM): a script this editor can follow

- Name the format (section 3) and the place it goes.
- Number the parts in the order they play: what each shows (from the material the company has, by file), the words
  said or shown, its seconds. The first part is the strongest picture with the hook.
- Words on screen: 1–3 per shot; numbers and prices only as the company confirmed them.
- Say what must still be filmed, in plain words (`video-script` → For filming), and one call at the end.
- Footage where nobody speaks: the brief is enough (what it advertises, every fact, the call); the studio writes the
  words from the pictures.
