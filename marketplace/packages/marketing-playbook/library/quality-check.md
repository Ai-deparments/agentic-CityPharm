---
title: Checking a finished clip before you hand it over
for: [montage]
about: "The measurements every clip gets — is it their voice, is it their face — with the thresholds, and what to do when one fails."
source: "Both measurements were built and run on real clips, 2026-11-29/30. The voice thresholds come from two real runs, +0.80 and +0.46."
---
# Checking a finished clip before you hand it over

A clip can look finished and still be wrong in a way the owner will catch in two seconds and you will not. One call, every
time, before anything is said about it:

```
creative:check_talking_video(request_id = "<from creative:generations>", voice = "<the recording it was made from>")
```

`deliver` is the summary: **yes** — hand it over; **ask** — say what is uncertain and let the person decide; **no** — do not
hand it over.

`talking-film:make_film` runs this check on every talking shot itself, lays the original recording over the video and fixes
the lips where the number says so; its report names the shots to look at. The rest of this topic is for a clip you made
with `creative:person_video`.

## 1. Is the voice ours?

MAGI-2 is given our recording as a reference, and it does not always use it. Measured: one clip matched the source at
**+0.80**, another at **+0.46**. Same model, same clone. The check compares the short-term energy of the clip's sound and
the source recording, allowing for a small shift (`voice.match`):

| Correlation | Meaning | What to do |
|-------------|---------|------------|
| **above +0.70** | our recording was used (`ours`) | ship it |
| **+0.45 to +0.70** | unclear — partly re-synthesised (`unclear`) | tell the owner, let them listen before anything else |
| **below +0.45** | a different voice (`another_voice`) | do not ship; offer `creative:lipsync_video` |

Two cautions. The measure compares **rhythm**, not timbre: it cannot tell a good impersonation from the real thing. And when
it is ambiguous, the owner's ear decides — they know the voice, the number does not.

The fix for a failed voice is the lip-sync over the generated video with the original recording, about 18 credits for five
seconds. Offer it with the price. Do not run it unasked.

## 2. Is the face right, and big enough?

Three frames — early, middle, late — are looked at beside the character sheet (Gemini through OpenRouter, `face`):

- **the same person in all three** (`same_person_in_frames`, `matches_photos`) — a face that changes between frames means
  the character sheet is too thin (`character-sheet`), not that the prompt was wrong
- **the face fills 25–30 % of the height** (`face_height_percent`) — below 20 % (`big_enough` false) the clip is not usable
  for this purpose, whatever else is right about it

`checked` false means nobody looked: say so, and ask the owner to look at the face. Never report a face check that did not
happen.

## 3. The obvious things

In `video`: there **is** a sound (a silent file is a failure, not a quiet one); `mean_volume_db` is roughly −25 to −15 (far
below that it sounds empty on a phone); the length is what was ordered, give or take a fraction; 1080×1920 for 9:16.

## Reporting

Four lines, in this order:

```
Tayyor: <the clip goes to the chat by itself>
Ovoz mosligi: +0.80 (bizniki)
Yuz: uchala kadrda bir xil, balandlikning ~27 %
Sarflandi: 15 kredit, balansda 982.5 qoldi
```

A failed measurement goes **first**, above the clip, in plain words. Never bury it under the good news — the owner finds out
either way, and the only variable is whether they heard it from you.
