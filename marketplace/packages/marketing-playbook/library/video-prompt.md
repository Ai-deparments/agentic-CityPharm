---
title: Writing the prompt for a talking video
for: [montage]
about: "The English prompt that goes with the references: the six blocks it is built from, the sentences that must be in it, and the words that spoil it."
source: "The two clips that worked on this project, 2026-11-29/30; the layered approach is the platform's ai-video-realism topic applied to one speaking shot."
---
# Writing the prompt for a talking video

The prompt is **English**, one paragraph, inside a code block. A one-line summary in the owner's language goes
outside the block so they can read what they are approving.

The references carry the face. The prompt carries everything else — and must not fight them. Never describe the
person's features in the prompt ("broad face, strong jaw"): you are asking the model to choose between your words and
the photographs, and words usually win. Say **"the man from the reference photos"** and stop.

## The six blocks, in this order

**1. Time and place.** When and where, concretely. "Evening, golden hour, just outside the glass entrance of a modern
office tower." Not "a nice business setting".

**2. Who and what they do.** "The man from the reference photos stands and speaks straight to camera."

**3. The framing, as a number.** "Chest-up framing: his head and face fill about 28 percent of the frame height."
This sentence is not optional — `character-sheet` explains what happens without it. With hand gestures the shot widens to
waist-up and the number drops to about 20 percent; `body-language` has that version and its limits.

**3b. Gestures and movement, with their seconds** — when the line has any. One sentence per phrase of the recording's
timeline, written as `body-language` shows. Without seconds the model spreads gestures at random over the clip.

**4. Wardrobe.** "Dark navy suit, open-collar white shirt." Keep it the same across a series or the person looks like
a different person.

**5. Light and background.** Physics, not adjectives. "Warm low sun on his face, out-of-focus city lights behind
him, light breeze in the air." Never "cinematic lighting", "professional", "beautiful" — those are results, and the
model cannot render a result.

**6. Camera and the lip-sync sentence.** "His lips move in exact sync with the provided audio reference and he says
nothing else. One continuous locked-off shot with a very slow push-in, no cuts."

That last sentence does real work. Without "and he says nothing else" the model sometimes adds mouth movement past
the end of the recording.

## A prompt that worked

```
Evening, golden hour. The man from the reference photos stands just outside the glass
entrance of a modern office tower and speaks straight to camera. Chest-up framing: his
head and face fill about 28 percent of the frame height. Dark navy suit, open-collar
white shirt. Warm low sun on his face, out-of-focus city lights behind him, light breeze
in the air. His lips move in exact sync with the provided audio reference and he says
nothing else. One continuous locked-off shot with a very slow push-in, no cuts. Calm,
confident, documentary look.
```

Result: the face held across the whole clip, the scene matched, the face measured about 27 % of the height.

## Choosing the scene

Five seconds is not enough for a second person, a location change, or a story. It is enough for one person, one
place, one sentence. So the scene's only job is to stop the scroll without stealing the face.

What works: outside a glass office at golden hour; a conference stage with a screen behind; a warehouse or shop floor
behind them; a corridor with depth behind them. What does not: a plain studio wall (nobody stops for it), a crowd (the
model spends its detail on strangers), walking for the whole clip (the face wobbles), a second speaker (that is a `film`).

## Camera

Locked off, or a push-in so slow it is almost still. Every bit of camera movement is motion the model has to invent,
and invented motion is where faces deform. "Handheld" and "orbit" — never in a talking shot. The one allowed move: when
they take a few steps towards the camera at the start (`body-language`), the camera moves back slowly at the same pace.

The exact words are added to the prompt by the platform: the model speaks the line again itself, and knowing the words it
keeps closer to our timing. Never write them in yourself.

## Series

Several clips of the same person must share wardrobe, location family, light and framing percentage, or the cut
looks like three different shoots. Write the scene block once and reuse it; change only the line being spoken.
