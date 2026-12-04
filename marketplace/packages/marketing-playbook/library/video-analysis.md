---
title: Video analysis (reels and ads)
for: [analytics, smm, montage]
about: "Watching a reel, an ad video or a post with video:watch_video (you see its frames yourself, with the speech and a deep breakdown measured on the server) or video:study_video (Gemini watches it): the fields and how to read them, a competitor's ad video and why it sells, and what to borrow."
source: "marketolog skills/shared/video-deep-analysis, skills/analitik/social-media-research (watching a video) and its reference video-study, adapted to watch_video / study_video and this platform's rules"
---
# Video analysis (reels and ads)

Write the analysis in the company's language, whatever language the video is in.

## Which tool

| Need | Tool |
|---|---|
| Any reel, video post, carousel or photo post, a file in `videos/` | `video:watch_video` — the first tool for any video: you see its frames |
| `watch_video` could not download it (YouTube often blocks servers), or a long video to summarise | `video:study_video` — Gemini watches it and reports (needs its key; about a cent a minute) |

Sources: our own Instagram post or reel (its link or media id; `brand=` when there are several accounts — take the
links from `social:post_stats`), another account's Instagram post, a YouTube or TikTok link (those only where the
company switched downloads on: otherwise the tool says so — use the numbers and captions of `social:competitor_posts`),
or a file a person put in `videos/` (a competitor's ad they saved, raw footage).

## Watching a video (`watch_video`)

1. **Pick on purpose.** The best and the weakest reel of the period (shares and saves per 100 reached in `post_stats`),
   or the one the question is about. Two or three videos, not twenty.
2. **Call it** — a fast-cut reel `frames: 20-24`; frame by frame `fps: 1` for a whole reel, `fps: 5` with `start: 0`,
   `end: 3` for the hook (a frame every 0.2 s: how the first second is built). Only the content matters (reading a
   carousel, what is said)? `analysis: "basic"`. Music only? `transcribe: false`.
3. **Look at the pictures that come with the answer.** Each contact sheet is a grid read left to right, top to
   bottom; every frame says `#n time`. In a whole video frames #1–4 are the first 3 seconds (the hook). Compare
   neighbouring frames: movement, text appearing, zooms. With a deep breakdown there is also one frame of each shot (in
   order) and the colours by shot.
4. **Put them together:** the frames + `transcript` + `metadata` (caption, views, likes, comments) + `analysis`.
5. **A long video** comes as a map: find the parts that answer the task in its `timeline` and call again with
   `start`/`end` (up to 5 minutes) for the deep look; the download is kept for a few hours, so it is not fetched again.
   The timeline's step follows the request: `bucket_seconds: 1` for second-by-second editing, 5–10 for the overall
   structure, 60 across a long video.
6. **A carousel or a photo post** comes slide by slide, in order: slide 1 is the hook; video slides have their own
   frames, transcript and analysis; `image_colors` gives each slide's colours.

## The deep breakdown (`analysis`, mode `deep`: a video or a part up to 5 minutes)

- `shots` — every cut and scene: start, length; `count`, `avg_sec`, `median_sec`, `shortest_sec`, `longest_sec`,
  `cuts_per_minute`, `cuts_in_first_3s`. Each scene has `brightness`, `saturation`, `contrast` (0–100), `warmth`
  (+ warm, − cool) and its 3 main colours.
- The frame of each shot (a picture): transitions, shot type, on-screen text. The colours by shot (a picture): where the
  colour changes sharply (for example cool → warm at the climax) and why.
- `music_sync`:
  - `cuts_on_accent` / `cuts_on_accent_pct` — cuts landing on accents in the music (kick, snare, hit);
    `accent_chance_pct` — the chance of landing there by accident. Say "edited to the music" only when the percentage
    is **1.5–2 times** above chance.
  - `bpm`, `beat_confidence` — the beat; when it is unreliable a `beat_note` comes back: then judge the rhythm by
    `cuts_on_accent` and name no tempo. `cuts_on_beat_pct` and `beat_chance_pct` only when the beat is reliable.
- `loudness_hits` — where the sound jumps (a drop, a hit) and whether a cut lands there (`cut_within_0.15s`).
- `silences` — the quiet parts.
- `audio` — the sound measured on the server (approximate: it hears no words, genre or track names; the words are in
  the transcript):
  - `per_second` — every second: `sound` (speech / speech_over_music / music / silence / other), `loud_db`, `pitch_hz`
    (the voice), `syllables`;
  - `voice` — `register` (low / medium / high), `intonation` from `pitch_range_semitones` (monotone < 4, natural 4–8,
    very expressive > 8), `pace` from `syllables_per_sec`, `loudness_steadiness`, `emphasis` (stressed moments, with time);
  - `music` — `present`, `where`, `energy` (builds / steady / drops), `under_speech` (a music bed under the voice);
  - `sound_effects` (low hit, click, whoosh, ding, with time), `audio_hook` (the first 3 s), `changes` (where the sound,
    the loudness or the voice's pitch shifts) — set them beside the cuts and the frames.
- `timeline` — in `bucket_seconds` steps: cuts, loudness, silence, brightness, saturation, beats. `legend` explains every
  field.

The map (a long video): `timeline` with `visual_changes` (sharp picture changes, approximate), `loud_db`, `silence_pct`,
`bright`, `sat`, and silences longer than 2 s. Many changes = editing / b-roll; few = a screen recording or a talking
person; a long silence = a demo or a pause.

## In the answer

Tell it the way a colleague would, in a few plain sentences the person understands at once: what the video is,
whether it works (or will) and why, and what we take from it or should change. The measurements above — the rhythm,
the cuts on the music, the colours, the voice — are for your own judgement, not for the answer: name one only when it
is the reason, in plain words and rounded ("nothing happens in the first three seconds", "the price shows up only at
the end"), never frame numbers, decimals, chances or colour names. Why it works comes from what it answers (a wish, a
pain, a doubt) and its numbers (reach, watch time, shares, saves); say "probably" when it is your reading. The full
technical breakdown only when the person asks for it, or for the video editor.

## A competitor's ad video — why it sells

Think it through with these questions, in this order, then answer as above: in plain sentences, why it sells and
the two or three moves we can borrow, nothing else unless asked:
- **The first 3 seconds:** what is shown and said (`cuts_in_first_3s`, frames #1–4, `audio_hook`), what makes a
  scroller stop.
- **Scenes:** their order with time — product, person, place, screen, price tag; what each scene is for.
- **Words:** the spoken text (`transcript`) and the on-screen text, line by line; the second the offer and the call to
  action appear.
- **Offer and proof:** the offer shown (price, instalments, gift, delivery) and the proof (stock, a real shop, reviews,
  numbers).
- **Rhythm and sound:** length, `avg_sec`, cuts on the music against chance, the music's mood, the voice's tone.
- **Why it most likely brings leads:** which pain, wish or doubt it removes, why this format and length, why this call.
- **What we borrow:** the technique, never the content — 2–3 concrete moves ("1-soniyada narx va 'nasiya' yozuvi",
  "do'kon ichidan qo'lda olingan kadr").

## When Gemini watches (`study_video`)

Only when `watch_video` could not download the video (it says so, and names this tool for a YouTube link) or a long
video is to be summarised. Gemini opens a YouTube link itself (public videos), watches and listens; say that the result
is what Gemini saw. Ask a `question` that the decision needs ("where does the offer appear?", "why would people share
this?"); the answer comes with the hook, the scenes with times, the sound, the offer and the call, the rhythm,
strengths, weaknesses and what to borrow. Do not ask for the same video again: keep the result.

## For each role

- **Analytics:** why the top reel won and the weakest lost, in the weekly report; one sentence each, with the numbers.
- **SMM:** the techniques to repeat in next week's reels; the hook and the call's timing for each planned reel.
- **Video editor:** the rhythm (scene lengths, cuts, cuts on the music) and the shots to copy as a structure,
  never as content: the technical breakdown is for it.
- **Analytics (competitors):** competitors' reels: the formats and hooks that repeat.

## Rules

- Describe only what the frames, the transcript and the numbers show; a word or a price you cannot read stays
  unreadable. Never describe a frame you were not shown.
- Never copy a competitor's content, music or people: only the technique.
- Compare like with like: a competitor's best reel beside our best reel of the same kind, with both sides' numbers.
- A demo answer (`"demo": true`) is not the company's video: say so, and don't plan on it.
