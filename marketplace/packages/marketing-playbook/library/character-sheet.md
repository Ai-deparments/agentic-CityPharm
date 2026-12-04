---
title: The character sheet — making the face come out right
for: [montage]
about: "The reference photographs that keep a real person's face: how many, which angles, how they are cut, how big the face must be in the finished frame, and why Soul is banned."
source: "Measured on this project 2026-11-25/30: a failed Soul attempt, then two successful reference runs; Higgsfield's own model catalogue (models_explore) for the Soul wording."
---
# The character sheet — making the face come out right

A character sheet is a small set of photographs of one real person, cut the same way, that goes into every generation
of that person. It is the single thing that decides whether the video looks like them.

## Why Soul is banned

Higgsfield Soul (`soul_2`) was tried first and failed. The catalogue entry explains it exactly:

> *"Only for a new photorealistic person created from text: influencer, editorial or fashion portrait. **Not for
> objects, animals, typography, image editing, or keeping a face from a reference.**"*

Soul **invents** a person who matches a description. It is not a likeness tool. On this project it produced a
narrower, younger, different man — and a different one in each frame. Training it on more photographs does not help;
it is doing what it was built to do.

Technically: `soul_2` takes a single media and its role is `image` — a starting picture, not a reference.
`gpt_image_2_6` takes `image_references`, up to 16. `magi_2` takes `image_references`, up to 10. Those are the
likeness models.

## How many frames, and which

**Six** is the tested number. Fewer than four and the face starts drifting; more than eight adds nothing measurable.

Cover these, one frame each:

1. Straight on, neutral
2. Straight on, smiling
3. Three-quarter turn, left or right
4. A second three-quarter, the other side or another setting
5. Mouth open, mid-speech — this one teaches the model the person's mouth
6. A different light or room, so the model learns the face rather than the lighting

## How a frame is cut

Head and shoulders, square, the face about a third of the height. Not a full-body shot: in a full-body photograph
the face may be 200 pixels across and the model has nothing to learn from.

A repeatable way to cut them, given any set of photographs:

```python
import cv2
det = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
# find the largest face, then take a square 3.1 x the face height,
# centred horizontally on the face, with the face 42 % down from the top edge
# resize to 768 x 768
```

(OpenCV 5 dropped the bundled cascades — pin `opencv-python-headless==4.10.0.84`.)

Studio portraits beat frames grabbed from a video. On this project the video frames gave a usable but soft likeness;
the studio photographs that replaced them gave a clearly better one, from the same model and the same prompt.

## How big the face must be in the output

**25–30 % of the frame height.** Write it into the prompt as a number — "his head and face fill about 28 percent of
the frame height".

This is not a styling preference. At 12–15 %, which is what you get if you do not say it, two things fail at once:
the likeness stops being readable and the lip movement stops being legible. Both of the project's early rejected
clips had a face at 12–15 %.

The one exception is a shot with hand gestures, which has to be waist-up: there the face may drop to about 20 %, never
below 18 % (`body-language`).

**No microphone in any frame.** A podium or headset microphone in a reference photo comes back in the video, in places
nobody put it. Swap such a photo for a studio portrait.

## Where the frames live

On the company's own server, one folder per person: `data/kreator/characters/<name>/`, six photos in it. The platform
uploads them to Higgsfield's storage itself, after a person approved the video. Or the six permanent links sit in
"Character sheet" on the Connections page (Higgsfield), which is then the standing sheet. Never publish a person's
photograph anywhere to get a link for it.

One sheet, kept. A sheet that changes between videos gives a face that changes between videos. The person in it agreed to
it: their photo is there because they sent it or said so.

## Checking a sheet before you trust it

Lay the six crops out as one contact sheet and look at them together. You are checking that it is obviously the same
person in all six, that no frame is blurred or badly lit, and that at least one has an open mouth. Two minutes here
saves a rejected clip later.
