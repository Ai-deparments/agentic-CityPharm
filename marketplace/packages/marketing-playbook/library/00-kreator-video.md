---
title: Making a talking video of a real person — start here
for: [montage]
about: "The entry point for the talking-video chain: the one tested route, which topic answers which question, and the order they are read in."
source: "Measured on Higgsfield and ElevenLabs, 2026-11-29/30, on this platform's own connectors. Every number here was produced by a run, not quoted from a vendor page."
---
# Making a talking video of a real person — start here

This chain makes one thing: a short vertical video in which a **real person** — whose face we have photographs of and
whose voice we have cloned — says a line we wrote. Reels, Shorts, a founder's hook, an advert with a face.

Read this topic first. It tells you which other topic answers the question in front of you. Do not read all of them.

## The one route that works

One `creative:person_video` call (the model **`magi_2`**) carries the face and the voice together:

```
voice            the recording: the file voiceover:recordings names
prompt           the scene, in English (video-prompt)
character        whose character sheet; empty = the standing one
```

The length comes from the recording, rounded UP to a whole second; the frame is 9:16 unless you say otherwise. There is no
separate image step.

**Who makes that call.** `talking-film:make_film` when the company has it (it is on with the Marketing templates): one
shot or several, one approval for the exact words and the most credits, the lips fixed where they drifted, the original
recording as the file's only voice, and the finished video in the chat by itself. Topic `film`. Without it you make the
call yourself (`talking-video`), check the clip (`quality-check`) and offer the lip fix.

**What this replaces.** The old route was "Seedance for the picture, then Sync Lipsync for the mouth" — two calls and
roughly three times the credits. Same job, one call. The numbers are in `cost-control`.

**What is forbidden.** Never `soul_2` (Higgsfield Soul) for a real person. Higgsfield's own catalogue says Soul is
*"Only for a new photorealistic person created from text … Not for … keeping a face from a reference."* Soul invents a
new human being who resembles the brief. It was tried on this project and produced a different, younger, narrower face
in every frame. Re-training Soul does not fix this; it is what the model is for. Details in `character-sheet`.

## The order of work

| # | Step | Topic |
|---|------|-------|
| 1 | Understand what the owner actually wants before spending anything | `user-intention` |
| 2 | Write the line, get it approved, make the voice, measure it | `voice-clone` |
| 3 | Check the character sheet is in place | `character-sheet` |
| 4 | Time the gestures and the movement on the recording's timeline | `body-language` |
| 5 | Write the model prompt around the scene; several shots: the screenplay | `video-prompt`, `film` |
| 6 | Price it, say the price, wait for yes | `cost-control` |
| 7 | Generate (the person presses Approve) | `film`, `talking-video` |
| 8 | Measure the result before showing it (make_film does it itself) | `quality-check` |

The account's own tools, models and traps: `higgsfield-mcp`.

## What each topic owns

One thing is written in one place. If you need a number or a rule, it lives in exactly one of these:

- **`user-intention`** — the questions to ask and the ones never to ask; when to stop and check.
- **`talking-video`** — the `magi_2` call itself: parameters, roles, duration arithmetic, what fails.
- **`character-sheet`** — the reference photographs: how many, which angles, framing, why Soul is banned.
- **`voice-clone`** — ElevenLabs: the clone, models, **pronunciation**, **intonation tags**, the length, the file.
- **`video-prompt`** — the English prompt: scene, framing percentage, camera, the lip-sync sentence.
- **`body-language`** — gestures, walking and intonation, timed on the recording's timeline.
- **`film`** — a screenplay of several shots and camera angles made into one film, and its direction rules.
- **`higgsfield-mcp`** — the account: tools, model catalogue, where photos and recordings live, the sign-in.
- **`cost-control`** — prices, `get_cost`, the approval rule, the per-generation ceiling.
- **`quality-check`** — measuring the face and the voice of a finished clip, with the thresholds.

## Three rules that override everything

1. **Nothing is generated before the owner says yes.** Not the picture, not the voice, not the video. The recording and
   the video wait for the Approve button in code; say the price first, in credits, and wait for the word anyway.
2. **The voice decides the length, not the other way round.** Never speed a recording up to fit a video. Round the
   video up to the recording.
3. **Measure the result before you call it done.** A clip that looks finished can carry a voice that is not ours.
   `quality-check` says how to tell, with numbers.
