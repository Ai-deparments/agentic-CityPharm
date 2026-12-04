---
title: The talking-video call (magi_2)
for: [montage]
about: "The one call that makes a real person speak: parameters, media roles, duration arithmetic, what the model refuses, and what it costs."
source: "Measured on Higgsfield MCP 2026-11-29/30: two finished clips, model catalogue read with models_explore, prices from estimate_video_cost."
---
# The talking-video call (magi_2)

MAGI-2 (Sand AI, `magi_2`) is the only model in the catalogue that takes a face **and** a voice as references and
returns a finished talking clip. Everything else needs two steps.

Read `character-sheet` and `voice-clone` first — this topic assumes both already exist. When the company has
`talking-film:make_film`, one shot of it makes this call, checks it, fixes the lips and delivers the file by itself
(`film`): use that, and this topic for what the model takes. Without it, the call is yours.

## The call

```python
creative:person_video(
    voice  = "voice/20261130-153000-ab12.mp3",   # from voiceover:recordings
    prompt = "<English, see video-prompt>",
    character = "<whose sheet>",                 # empty = the standing one
)
```

The platform turns this into what MAGI-2 expects: the character sheet as image references, the recording as the audio
reference, 1080p. You never write the roles, upload anything or choose the model yourself. The call first becomes an
approval with its price; nothing leaves the server and nothing is spent until a person presses Approve.

## What the model accepts

| Parameter | Value |
|-----------|-------|
| `duration` | 4 – 30 seconds, whole numbers |
| `resolution` | **1080p only** — there is no cheaper setting, so "make it lower quality to save credits" is not possible |
| `aspect_ratio` | `9:16` for Reels; also 21:9, 16:9, 4:3, 1:1, 3:4 |
| photos of the person | 1 – 10, six is the tested number |
| the recording | 2 – 30 seconds, one file |

**A first frame cannot be combined with reference media.** An approved still as the first frame would lose the
character sheet entirely, and the face would depend on that one picture. The tested route uses references.

## Duration arithmetic

The recording decides. Measure the finished mp3, round **up** to the next whole second:

```
5.56 s recording  ->  duration 6
4.28 s recording  ->  duration 5
7.10 s recording  ->  duration 8
```

Never speed the voice up to reach a lower number. 11 % faster sounds hurried, and a hurried voice is exactly what the
clone was made to avoid. One second of model time is not worth it.

The leftover fraction becomes a natural beat at the end of the shot. That is fine and usually looks better than a cut
on the last syllable.

## Price

Priced per second, flat, with no cheaper resolution to fall back on. The numbers and the comparison with the other
routes live in `cost-control`. Quote every run with `creative:get_cost(kind="video", model="magi_2", seconds=N)`
before the call.

## How long it takes

MAGI-2 is slower than Seedance. The two measured runs took roughly **4 and 11 minutes**. After Approve it
is `in_progress`: `creative:generations` gives its `request_id`, `creative:generation_status` its result. Do not tell the
owner "a minute": say "a few minutes", set a follow-up (schedule_followup, 12 minutes) and look when it comes.

## What comes back

1080×1920 h264 with an AAC track, a fraction of a second longer than the duration asked for (6 → 6.16 s).

**Do not hand it over as it comes.** The recording is a reference, not a soundtrack: the model speaks the line again in its
own imitation, and on one of three measured runs that ended in garbled words. `make_film` never delivers the model's own
sound: the original recording is laid over the video, and when the mouth did not follow it, the lips are matched first.
When you made the call yourself, run `quality-check` first: that check is the difference between delivering the owner's
voice and delivering a stranger's.

## Known failures

- **"Requires basic plan or higher"** — the account is on the free tier. Ask creative:balance; the credited account
  may be a different login (Connections → Higgsfield shows which plan is signed in).
- **Not enough credits** — the quote is refused before anything is made. Nothing is spent.
- **`ip_detected`** — Higgsfield flagged the content; the connector reports it as failed. Confirm the rights in
  Higgsfield; do not retry blindly, each retry costs.
- **A face that drifts between frames** — the character sheet is too thin or the frames are low quality. Not a prompt
  problem. See `character-sheet`.
