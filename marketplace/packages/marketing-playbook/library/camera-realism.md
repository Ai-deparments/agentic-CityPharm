---
title: Camera realism for UGC and story videos
for: [smm, montage]
about: "When an AI video must look shot by a real person on a phone (UGC, street or shop scenes, story adverts): the eight camera moves with their English prompt lines, how to combine two or three, the ready combinations, the limits, and the question to ask before generating."
source: "Bobur's montajor agent (github.com/Bobur2050/montajor-agent): recipes/craft/kamera-realizm.md, the owner's knowledge given 2026-10-20, adapted to creative:generate_video and the video studio"
---
# Camera realism for UGC and story videos

For an AI video to look like **a real shot** and not an "AI clip", the camera has to behave like a camera in a
person's hand: it shakes, it is late, it makes mistakes, it reacts to what happens. This is the camera layer of the
ai-video-realism topic (its layer 2), made concrete.

**Use it for:** UGC, "a customer filmed it" reels, street and shop scenes, story adverts.
**Never for:** catalogue shots, white backgrounds, flat lays, logos, price cards, a "premium / smooth" request — there the
camera is steady and clean.

## The eight moves

| Move | What it gives | When | Line for the prompt (English) |
|---|---|---|---|
| **Handheld** | small natural shake; the camera responds to the action | almost any UGC — **the base layer** | `handheld camera, subtle natural shake, operator subtly reacts to the action` |
| **Crash zoom** | a sudden fast zoom, as if the camera is surprised | the hook, an unexpected detail | `sudden crash zoom in on <object>, fast, as if the camera is surprised` |
| **Voyeuristic** | as if this moment was never meant to be filmed | mystery, intrigue, a "stolen" shot | `voyeuristic framing, shot past <door / rack / clothes>, as if this moment shouldn't be filmed` |
| **Whip pan** | a fast turn toward something unexpected | moving to a second event in the scene | `quick whip pan toward <event>, camera reacts to the sound` |
| **Walking backwards** | the operator walks backwards, uneven steps | a person walking toward the camera, street, get-ready-with-me | `operator walking backwards in front of the subject, uneven footsteps` |
| **Blocking the frame** | someone passes in front and hides the shot for a moment | a living place. **Almost never seen in AI video → the strongest sign of "real".** Write it on purpose | `a passerby briefly crosses in front of the camera, blocking the frame for a moment` |
| **Exposure adjustment** | stepping outside, the camera struggles with the light | through a door, turning to a window | `camera exposure adjusts as the subject steps outside, briefly overexposed, then settles` |
| **Focus hunting** | the lens searches before it locks | close-ups, a product picked up | `focus hunting, the lens briefly searches before locking onto <object>` |

## The main rule — combine

One move is a trick. Two or three together are a real video.
The formula that works: **handheld (base) + one reaction to an event + one technical flaw.**

Ready combinations:

1. **A product shown in the street** — handheld + walking backwards + blocking the frame
2. **Leaving or entering a shop** — handheld + exposure adjustment + whip pan
3. **A close detail (fabric, button, label)** — handheld + crash zoom + focus hunting
4. **An intrigue hook (first 2 seconds)** — voyeuristic + handheld + whip pan
5. **A child playing, a lively scene** — handheld + whip pan (following the movement) + focus hunting

## Limits

- **Four or more moves in one shot** look like a broken camera. Three at most.
- The camera layer **does not replace the scene**: it comes after the scene and the character, on top of them.
- Its place in the prompt: Kling 3.0's layer 5 (camera), Seedance 2.5's camera block (the ai-video-models topic).
- It works together with the story layer (story-craft): realism is the look; it does not save a weak story.
- A product, its label and logo stay exactly as in its reference photos whatever the camera does.

## Here

- `creative:generate_video`: add the camera line to the shot after the scene and action; 5–10 s a clip.
- The video studio's AI videos (`video:cut_clip` with `ai_video`, `video:ad_video` with `ai_videos`) are written by the
  studio: to ask for this look, say it in `notes` ("the AI videos handheld, phone-shot, one passerby crossing").
- An edit plan for real footage: write the move for the person filming ("walk backwards in front of her, let a passerby
  cross once").

## The question before generating

"If a person had shot this frame on a phone, what flaw would be natural?" The answer is the camera layer to add.
