---
title: The cloned voice — text, intonation, length
for: [montage]
about: "ElevenLabs: which model, how intonation tags work, why the recording's length rules the video, and how to put the file where the video model can reach it."
source: "Measured on ElevenLabs 2026-11-30 with a real cloned voice: the model list, tag behaviour confirmed by the API's own error, five generations timed."
---
# The cloned voice — text, intonation, length

The video model does not speak. It receives a finished recording and moves the mouth to it. So the recording is made
first, and everything downstream — the video's length, its price — follows from it.

## The rule that comes before the tools

**Never generate a line the owner has not approved.** Write the text, show it, wait; then make_recording asks for the
approval with the exact words in it. Characters are a paid quota and a clone speaking an unapproved sentence is worse
than no clip at all. One approval, one generation.

## Which model

| Model | Languages | Max chars | Use it for |
|-------|-----------|-----------|------------|
| `eleven_v4` | 94 | 100 000 | **the default** — best Uzbek, longest input |
| `eleven_v3` | 74 | 5 000 | when you want the strongest reaction to intonation tags |
| `eleven_v4_turbo` | 94 | 100 000 | when speed matters more than nuance |

The settings of the measured runs are built in: stability 0.4, similarity 0.85, style 0, speaker boost, mp3 128 kbit/s.

## Uzbek text

Send **Latin** Uzbek. Cyrillic degrades the voice badly (make_recording refuses it) — transliterate before sending, and
remember that a word-initial `е` becomes `ye`.

## Pronunciation: everything is said in Uzbek

The voice reads English spelling in English: a brand written the English way came out as English in the middle of an
Uzbek line, the one jarring word in an otherwise good clip. So the line that reaches the voice is rewritten first, by
the platform, never by hand:

1. **The company's own names** come from its list (Connections → ElevenLabs, "How your names are said in Uzbek"):
   `Demo Academy` → `Demo Akademiya`. A suffix after an apostrophe follows by itself: `Demo Academy'da` →
   `Demo Akademiyada`. A new brand, product or person's name spelt the English way belongs in that list: say so, and
   until it is there ask how it is said and give the whole line as `spoken`.
2. **The usual abbreviations** are read letter by letter with Uzbek letter names: `CRM` → `Se-er-em`, `KPI` →
   `Ka-pe-i`. A word in capitals ("SIZ") stays a word.
3. **Ordinary words** you write the way an Uzbek speaker says them: `biznes`, `onlayn`, `marketing`, `menejer`, `sayt`.
   Numbers as words when they matter.

Write names as they are spelt. The approval shows the line as the voice will say it, with the written form beside it when
the two differ, and captions always show the written form. If a word's Uzbek form is not obvious, ask before the
recording: a wrong pronunciation costs the whole clip.

## Intonation

Tags in square brackets change delivery. They are confirmed to work: the API strips them before speaking, which it
proves by refusing a request that is nothing but a tag —

> *"All inputs must include non-empty text after removing speaker tags and emojis."*

So `[excited]` is never read aloud. Useful ones:

```
[excited]  [whispers]  [laughs]  [sighs]  [sarcastic]  [curious]
[pause]    [short pause]
```

Put the tag immediately before the words it should colour:

```
[excited] Biznesingizda eng ko'p yo'l qo'yiladigan beshta xato! [pause] Men hozir sizlarga tushuntirib beraman.
```

**Tags change the length.** The line above ran 6.61 s with tags and 5.72 s without — the `[pause]` alone added nearly
a second. Never predict duration from the character count once tags are in play. Measure the file.

Two tags in a five-second line is plenty. A hook usually needs one: `[excited]` at the front, or `[pause]` before the
payoff.

## Measure the file

`make_recording` and `recordings` give the exact `seconds` and the `video_seconds` that follow (rounded up to the next whole
second, at least 4). That is the only input to the video's length. The silence after the last word is cut by itself, and
`timeline` says which second each phrase and pause is at: `body-language` writes the gestures on it.

Do **not** speed the recording up to fit a shorter video. A voice clone exists so the person sounds like themselves; an
11 % stretch undoes that for the sake of 2.5 credits.

## Publishing the file

Nothing to publish. `voiceover:make_recording` keeps the mp3 on the company's server (`data/kreator/voice`) and sends it to
the chat to listen to; `creative:person_video` takes it by the file name `voiceover:recordings` gives, and uploads it to
Higgsfield only once the video is approved.

## The voice may not survive the video

MAGI-2 does not always use the recording it is given: it listens, then speaks the line again in its own imitation.
Measured on one clone: **+0.80**, **+0.46** and **+0.36**, the last one garbling its closing words. `make_film` therefore
always lays the original recording over the video and fixes the lips when they do not follow it. When you made the clip
with `creative:person_video` yourself, verify it every single time (`quality-check`), and if it fails say so and offer
the lip-sync (`creative:lipsync_video`, about 18 credits for 5 s) rather than shipping a stranger's voice.
