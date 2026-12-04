---
title: Realism layers for AI images and video
for: [smm]
about: "Read before every image or video prompt: the 8 layers that make an AI frame look real, word lists, the AI-tells checklist."
source: "marketolog skills/content-maker/ai-video-prompt/references/realism-stack; the layered, physics-first idea from Shahlo Alikhanova's public Reels (instagram.com/shahlo.alikhanova); adapted"
---
# Realism layers for AI images and video

Every image prompt and every video shot is built from these 8 layers. **Fill every layer**: the model fills an empty
one with its own "average", and exactly that averageness makes a frame look artificial. (The word lists come
from a working team's practice; the idea — layers, physics instead of result words, light and shadow agreeing — was shown publicly by an
Uzbek-language AI creator, see `source`.)

## 1. Capture story
**How** the frame was taken: who, with what, at which moment. The other layers (camera, light, colour, composition)
follow it and must not contradict it.
- "candid phone photo taken by a friend, mid-sentence, not posed"
- "frame grabbed between two takes, subject not ready yet"
- "documentary shot by a colleague during a real meeting"
- "selfie video held at arm's length, walking"

## 2. Camera and lens
| Focal length | Effect | When |
|---|---|---|
| 24–28 mm (phone) | everything in context, slight distortion at the edges | UGC, selfies, a car, a kitchen, a small room |
| 35 mm | both the person and the place read | lifestyle, "a day in my life", street, office, shop |
| 50 mm | close to the human eye, neutral | talking to camera, testimonials |
| 85 mm | background softens, the person separates | portrait, close-up, emotion |

Also: the camera's height (eye level, slightly above, low angle), how it is held (handheld, tripod, gimbal), where the
focus is, and for video the movement.

## 3. Light — physics, not result words
Never "beautiful / cinematic / professional lighting": they describe nothing. Structure: **[source] [from which
side], [quality], [what it does to the face or object]**.
- window: "soft daylight from a large window on the left, wrapping the cheek, falling into gentle shadow on the
  right" — intimate, UGC;
- golden hour: "low warm sun behind the right shoulder, thin rim of light on the hair, long soft shadow on the
  ground" — dreamy, warm;
- midday sun: "hard midday sun from above, crisp short shadows, slight sheen on the forehead" — energy, street;
- phone flash: "on-camera phone flash at night, flat frontal light, hard shadow on the wall behind" — the "this is a
  real photo" feeling;
- mixed: "warm desk lamp above, cool blue evening light from the window, both colours meeting on the face" — a real
  interior.
**Rule**: the shadow falls away from where the light comes from (say it again in the composition layer). Light and
shadow that disagree are a tell viewers sense even when they cannot name it.

## 4. Skin and material texture
Skin: "visible pores on the nose and cheeks", "fine vellus hair on the jawline", "slight natural shine on the
forehead", "uneven skin tone around the eyes". Hair: "a few flyaway hairs catching the light". Materials: the folds and
weave of fabric, scratches on metal, a crease in paper, wear marks on a desk, condensation on a cold bottle.

## 5. The imperfection budget
A real photo always has small flaws — add **2–4** on purpose:
- a slightly crooked frame, the horizon tilted 1–2°; something cut off at the edge of the frame;
- slight motion blur on a hand or hair; the focus a little in front;
- a random object in the background (a cable, a mug, a person walking past);
- phone-camera noise in low light.
Too many → a broken photo; none → a "too perfect" AI image.

## 6. Colour and grading
A real camera's look: "natural colours, slightly muted, true-to-life skin tones", "iPhone-style processing", "no heavy
colour grade". Brand colours go on clothes, walls or objects (with their HEX), never as a tint over the whole frame.
Don't push saturation in street or natural shots.

## 7. Composition and asymmetry
The person slightly off centre; hands in a natural position (in a pocket, holding something); the head slightly
turned; background details asymmetric. A poster needs clear empty space for its words ("upper third empty, plain
wall"). The shadow direction matches layer 3.

## 8. Constraints — written as what you want
A model sometimes reads "no …" the wrong way round. First write what you **want**, then a short negative list:
- not "plastic skin" → "natural skin texture with visible pores";
- not "no cartoon look" → "realistic photograph, true-to-life proportions";
- not "no extra fingers" → "hands with five fingers, natural pose, partly in pocket".
Then a short `Negative:` line (no text, no logos, no watermark, no distorted hands or faces) when the model supports it.

## AI tells — check the prompt and the result
- skin too smooth or waxy; eyes too glossy or too symmetric;
- strange hands and fingers; identical teeth;
- light and shadow disagree; several suns;
- a background too clean, or with a repeating pattern; meaningless lettering;
- a too "perfect" composition, everything centred;
- clothes, objects or the product change from shot to shot (video);
- the product's shape, colour or label differs from its real photos.
A tell found → write that layer more precisely and generate again. Never send on a result with a tell in it.

## Keeping a character (and a product) the same
A real person, only with their consent: crop the **face** (frontal, sharp) and the **full body** (with the clothes)
from their photo separately and give both as references: "same person as the reference images: face from reference 1,
outfit and body from reference 2". Write the clothes precisely in the card and repeat them in every shot. A product:
its real photos as references, its shape and colours written out in every shot. In a video, each next clip starts from
the previous clip's last frame (topic `ai-video-prompt`).
