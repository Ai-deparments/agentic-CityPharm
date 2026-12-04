---
title: Image prompts
for: [smm, montage]
about: "Writing an image prompt: the 7-part skeleton, the brand DNA modifier, remixing a reference, edits, realism, series, the brief before generating."
source: "marketolog skills/designer/image-prompt, adapted; AI Master (Nano Banana Pro guide: consistency chain, brand pack, edits); Tao Prompts (word order, realism, light); Mike Futia (brand DNA modifier, static ad templates, prompt log)"
---
# Image prompts

The difference between "a nice post" and a professional result is this topic. Ready templates, the camera and light
vocabulary and worked examples: `image-prompt-templates`. Which model: `image-models`. Prompts are always written in
English, in a code block; everything around them is in the person's language, and the prompts are never translated.

## Why a prompt fails (5 reasons)
1. The reference was described in words instead of attached: pass it as a link in `reference_urls`.
2. "What" is said, "how" is not (light, camera, material, mood).
3. Three contradicting wishes (minimal + rich detail + lots of text).
4. Not in the model's language (`image-models`).
5. No brand DNA: colours and mood are random. The brand kit first, then the prompt.

## The skeleton — 7 parts, in this order
```
[0 BRAND DNA]   the 50-75 word modifier (below), at the start of every prompt
[1 SUBJECT]     who/what, pose, expression, clothing; the product with its exact colour
[2 COMPOSITION] framing (close-up / medium / wide), placement (centered, left third),
                the empty zone for text (where), eye level
[3 ENVIRONMENT] background, props, depth (shallow / deep), clean or contextual
[4 LIGHT]       source + direction + effect ("soft window light from the left creating
                rim light", golden hour, softbox, hard noon sun), shadows, never one adjective
[5 STYLE]       photo / editorial / 3D render / flat illustration / collage; camera + lens
                (85mm portrait, 35mm street, macro + "sharp detail", wide-angle architecture)
[6 COLOR]       3 HEX and which one is the accent; "accurate product color"
[7 CONSTRAINTS] no text, no letters, no logo, no watermark, no extra fingers, no clutter,
                keep the face natural, do not change the product's shape
```
60–140 words plus the modifier; at 200+ words the model loses what matters.

## The brand DNA modifier
A 50–75-word English paragraph in front of **every** prompt. It is not invented each time: take it from the brand kit in
the company's documents (`knowledge:search` "prompt modifier", "brand kit"). None there: build it from the brand kit,
say it is new, `remember` it, and suggest the person add it to the brand document.
Contents, in this order: brand name + one sentence on what it is · 3 HEX (the accent for highlights only) · type
character (not a font name: `bold geometric sans-serif headlines`) · light mode (`soft diffused daylight, warm
highlights, cool shadows`) · 3 mood words · one thing to avoid.
Template: `{BRAND} is {one-line description}. Visual system: primary {HEX1}, secondary {HEX2}, accent {HEX3} for
highlights only; {type character}. Photography: {light mode}, {camera feel}, {environment feel}. Mood: {m1}, {m2}, {m3}.
Avoid: {forbidden}.`

## From a reference to our version (remix)
Go through the reference analysis (`composition`, the reference card in `design-idea`) line by line:
- layout, kind of focus, the hook mechanism, the light's character → **keep**;
- the person (face, gaze to the camera), clothes, setting, props → **from the brand** (its photo direction), never
  copied from the reference;
- the object (their person or product → ours), the accent colour → **replace**; the text → into the spec.
Start, whenever a reference is attached: `Use the attached images as brand reference. Match the exact product colors and
brand tone precisely. Recreate the composition and mood of the reference image, but replace the subject with …` — list
the changes. End: `Keep everything else consistent with the reference.` The product: 1–3 real photos as links.

## Edits: change + keep
An edit is `creative:generate_image` with the current image's link in `reference_urls` and a prompt with **one change +
at least 2 "keep / preserve" clauses** (face and expression, proportions and pose, shadows, product colour and shape,
perspective).
- Background: `Replace the background with {X}, maintain natural lighting on the subject, preserve original shadows,
  clean edges`
- **Removal says what fills the place:** `Remove {X}, seamlessly fill with {sky / wall}, maintain lighting and
  perspective`; without it the spot looks strange.
- Strength words: effects are **subtle**; "dramatic" on one element only. Skin: `realistic pores and character lines`;
  candid looks: `candid, genuine, not posed`. All variants: `image-prompt-templates`.

## Word order and realism
- **First = dominant.** Subject + camera angle first; style, light and genre in the middle; grading and camera/film at
  the end. To strengthen a term, move it forward.
- **Realism needs all three:** one angle (`low angle`, `close-up`) + one grade (`muted tones`, `warm tones`) + one
  camera or film (`35mm`, `shot on an iPhone`, `Kodak Portra 160`). One missing: the "AI look" stays.
- **Light in 2–3 terms:** source + direction + effect: `soft window light from the left, shadows on face, rim light on
  hair`. One word (`nice lighting`) is a reject.
- **≤ 7 style terms:** 1 angle · 1 lens or film · 1–2 light · 1 grade · 1 genre or mood · at most 1 booster
  (`cinematic` OR `dramatic`, not both).
- **A person always gets an expression** (`happy`, `tired`, `confident`), otherwise a neutral mannequin. Clothes: the big
  item first; the product's colour before the product's name.

## The consistency chain (series, character, brand pack)
- **Chain:** generate → the **last approved result** becomes the reference → exactly **one variable** changes (setting,
  audience) + `keep all other elements identical, including colors, layout and style`. Attach the last approved result,
  not the first original, or the series drifts.
- **Point at the reference:** an attached image needs `from the attached reference image` / `the same character from
  the reference image` / `matching the attached color palette exactly` in the prompt, or it is ignored.
- **Brand pack = up to 6 references with named roles:** 2 product angles, a palette card, a moodboard, a photo-style
  sample (the logo itself is never redrawn: it goes on in the layout). `product from images 1 and 2, palette from image 3`.
- **Character:** one portrait (age, hair, clothes, expression) → its result becomes the reference → `The same character
  from the reference image at …`: one face, 4+ scenes. Only invented characters or real people from their own photos.

## The negative list (every prompt, short)
`no text, no letters, no logo, no watermark, no extra fingers, no distorted face, no blurry product, no clutter`. Add
`no navigation arrows, no pagination dots, no UI chrome` whenever the reference is a carousel or a screenshot (the model
copies them otherwise). There is no exception for "short text": every word, price and logo goes into the text-layer spec.
No quotes inside quotes; an inner quote in single quotes.

## Draft → final
1. **Draft:** one image per idea (the safest first). Look at it, or have the person look (`design-review`); never
   assume it is good.
2. **Choose** (you, or the person when they asked for options): it must pass `design-review` with 12/15 or more.
3. **Refine the chosen one** with one change per generation (the edit formula); ≤ 3 generations per idea.
4. **The design log:** after delivery, `remember` one note: format · the full prompt (with the modifier) · the model
   that ran · ratio · reference links · score · what worked and what to avoid. `recall` it before the next job: most of
   the quality comes from your own log.

## The brief before generating
SMM (Zubayr) writes it, then generates. The brief has: the idea in one line · the format and ratio
· the model and why (`image-models`) · the reference links, each with its role · the prompt in an English code block ·
what to check in the result (`design-review` items 1, 2, 3, 7) · the text-layer spec (`text-layer`). SMM asks
`creative:get_cost`, generates the draft, and refines only the chosen one. When SMM is asked simply to prepare a post,
its answer stays the caption; prompts, prices and checks are shown only when asked.

## Control questions before sending a prompt
Modifier first? Reference attached as a link and pointed at? Angle first; light = source + direction; lens or film? An
expression on the person? The text zone, 3 HEX, the ratio? An edit: one change + 2 "preserve"? No contradicting pair?
No text, letters or logo asked of the model? A draft first?
