---
title: Style presets (a photo + one word → a finished picture or video)
for: [smm, montage]
about: "When someone sends a photo with a style word (/studiya, /kino, /hashamat, /neon, /olov, /arvoh, /multfilm, /oyinchoq, /storis): how words combine, what each keeps and changes, its master prompts for a picture and a 5-second video, what to adapt by subject, and what never to do."
source: "Bobur's montajor agent (github.com/Bobur2050/montajor-agent): recipes/presets (README, nine presets and the template), without the client they were written for, adapted to creative:generate_image and creative:generate_video"
---
# Style presets

A person sends a photo (or a video) and writes one Uzbek word in the caption: `/kino`, `/hashamat video`… They never
write the long prompt: **you build it** from the preset below, rewritten for that photo. Never send a master prompt
blindly — fill every `{…}` from what the photo shows and take only the "never" lines that apply.

## The words

| Word | Kind | What it does |
|---|---|---|
| `/studiya` | main (alone) / purpose | a clean studio product photo, true colours, for a marketplace or catalogue |
| `/kino` | style (alone = main) | film light and composition; the content stays |
| `/hashamat` | main alone, else style | premium / luxury advert |
| `/neon` | main | neon light, a night-city mood |
| `/olov` | main | fire behind, sparks, warm dramatic light |
| `/arvoh` | main | cinematic mysterious fog, spectral light (the reference preset) |
| `/multfilm` | main | a 3D animated film frame |
| `/oyinchoq` | main | a collectible toy figure in a display box |
| `/storis` | format | 9:16 with safe space for text |
| `video` (the word) | result | a 5-second video from the picture |

Parameters: `kuch=past|orta|yuqori` (strength; `orta` by default), `davomiylik=5` (seconds).

## How words combine

1. **The media first.** No photo or video → one short line: "Send a photo or a video with the word in the caption."
2. **Read the words.** Every `/word`, the word `video`, the parameters. An unknown word → offer the nearest one, generate
   nothing.
3. **Look at the photo** (for yourself, not in the answer): the subject, its trade (clothes, food, car, person,
   building…), background, light, angle, a logo or words on it, a person or a child, the photo's quality.
4. **Order:** one MAIN (the creative change) → STYLE (`/kino`, `/hashamat`) → PURPOSE (`/studiya`) → FORMAT (`/storis`)
   → RESULT (`video`).
   - Two main words (`/arvoh /olov`): the first is the main one, the second only a light accent; if they do not fit,
     say so in one line.
   - A conflict (each preset's "clashes with"): the first written wins; say "X was dropped: it clashes with Y".
   - Only a style or a format (`/kino` alone) → it acts as the main one.
5. **What is kept is the most important rule.** The product's shape, colour, logo and label, and a person's face never
   change unless the main word changes them on purpose (`/oyinchoq`, `/multfilm`).
6. **The prompt, in English, no filler, blocks in this order:** context → keep → creative direction → fit to the subject
   → setting → light → composition → [camera → motion] (video) → quality → never.
7. **The tools.** Picture: `creative:generate_image(prompt, model, aspect_ratio, reference_urls)` with the person's photo
   as the reference (a public https link). Video: `creative:generate_video(prompt, seconds, model, start_image_url)` from
   the finished picture — picture first, then video, two steps. `creative:get_cost` first; a child in frame → never a
   model that is not allowed for children.
8. **Asking first.** A photo + a word is the order itself for **one picture**: make it. A **video**, several variants,
   or a cost above the usual → one line first: `🎬 /arvoh video → <model>, 5 s, ~$N. Yes?` and wait for the yes.
9. **The answer.** The file + one line: `✅ /oyinchoq · <model> · $0.07`. Under it: "Again? Or try `kuch=past`."
10. **Learning.** A bad result or a better way → `remember` it; the same preset failing the same way three times →
    tell the head of marketing so the preset is fixed.

## /studiya — clean studio product photo

Keeps the product 1:1 (shape, **true colour** — the buyer chooses by it — texture, stitching, prints, logo, label);
changes the background, light, shadow, straightens the angle a little, smooths wrinkles. Clashes with `/neon`, `/olov`.
```
Use the attached image as the exact product reference. Reproduce {SUBJECT} faithfully: identical shape, true colors, fabric/material texture, stitching, prints and logo {LOCKED_DETAILS}.
Create a professional e-commerce studio photo.
BACKGROUND: seamless {BACKGROUND_COLOR} studio background, clean and even.
LIGHTING: large softbox key light, soft fill, subtle top light, accurate white balance, true-to-life colors, gentle natural contact shadow under the product.
PRESENTATION: {PRESENTATION} — neatly arranged, wrinkles smoothed but fabric still natural.
COMPOSITION: product centered, fills about 75% of the frame, straight-on or slight three-quarter angle.
QUALITY: sharp commercial catalog photography, no color cast, no artifacts.
```
`{BACKGROUND_COLOR}`: light grey-white (#f2f2f2); warm cream for soft goods; light grey for a white product.
`{PRESENTATION}`: clothes → ghost mannequin or a neat flat lay; shoes → a pair at three-quarter; cosmetics → standing,
front on; a packet → the front label readable, never redrawn. Video (if asked): a slow 360° turntable on the same
background, no deformation, no colour change. Never: change colours or grade them, invent details or logos, rewrite a
label, add props (unless `/hashamat`).

## /kino — film light and composition

Keeps the subject, faces, clothes, product, the scene's content and layout, the logo; changes the light, grade, depth and
crop. As a style it adds only: `CINEMATIC TREATMENT: motivated directional lighting, shallow depth of field, subtle film
grain, refined color grade with gentle teal-orange separation, widescreen-style framing with strong visual hierarchy.`
Alone:
```
Use the attached image as the reference. Keep the subject, scene content and layout: {LOCKED_DETAILS}.
Re-light and re-grade the image as a frame from a high-end feature film.
LIGHTING: motivated key light from {LIGHT_SOURCE}, soft negative fill for sculpted shadows, subtle rim light.
DEPTH: shallow depth of field, gentle background blur, foreground-midground-background separation, light atmospheric haze.
COLOR: cinematic grade — {GRADE} — natural skin tones preserved.
COMPOSITION: refine framing for strong visual hierarchy, no content changes.
QUALITY: photorealistic, subtle film grain, no over-processing.
```
`{GRADE}`: day → warm golden hour; night → cool blue with warm practical lamps; food → warm and rich; interior → soft warm
evening. Video camera by subject: portrait slow push-in, product slow orbit, car low tracking, architecture slow reveal,
food small push-in; "no cuts, no morphing, no identity drift, no color flicker. 5 seconds." Never add objects, change
colours or identity, or darken it until the subject is hard to read.

## /hashamat — premium advert

"Expensive" = few elements, high quality. Keeps the product's shape, colour, logo, label, packaging, a garment's cut, a
face; changes the surface, background, light, composition, palette.
```
Use the attached image as the exact product/subject reference. Keep {SUBJECT} identical: {LOCKED_DETAILS}.
Create a high-end luxury advertising image.
SET: {LUXURY_SET} — minimal, one or two refined props at most.
LIGHTING: soft large key light with controlled gradient, elegant rim light on edges, precise reflections that respect the material, deep refined shadows.
COMPOSITION: generous negative space, subject slightly off-center following the rule of thirds, calm balanced layout.
COLOR: restrained palette derived from the subject plus one noble accent (champagne gold, deep emerald, ivory or black).
QUALITY: flagship brand campaign photography, ultra-sharp subject, flawless surfaces, no clutter.
```
`{LUXURY_SET}`: perfume → black glass or marble, water drops; clothes → silk, a cream boutique; watches and jewellery →
velvet; interior → warm evening light, **the room's layout never redesigned**; food → fine-dining plating; car → a closed
showroom. Video: a very slow orbit or push-in, a soft light sweep across the surface. Never: another luxury brand's logo,
many props, plastic skin.

## /neon — neon light, night city

Neon falls **only as light**: the product's and garment's true colours stay readable. Keeps faces, anatomy, shapes, logos,
words; changes the background, light, contrast.
```
Use the attached image as the identity and product reference. Keep {SUBJECT} exactly recognizable: {LOCKED_DETAILS}. The subject's true colors must remain readable; neon affects only the lighting.
LIGHTING: two-color neon lighting — {COLOR_A} key light from one side and {COLOR_B} rim light from the other, soft falloff, realistic skin/material response, subtle glow bloom.
ENVIRONMENT: {ENVIRONMENT_ADAPTATION} at night — wet reflective ground, out-of-focus neon shapes in the background (abstract tubes, no readable signs), light haze.
COMPOSITION: subject centered in the brightest zone, strong separation from background, cinematic depth of field.
QUALITY: photorealistic, crisp detail on the subject, clean reflections, controlled saturation.
```
Default pink #ff2d95 + cyan #00d4ff; a clash with the product's colour → a contrasting pair. Children: soft pastel neon
in a play room, not a night street. Never: recolour the product, readable signs or random words, strobe flicker.

## /olov — fire behind, sparks

Fire **never touches** the subject: it is behind, at a safe distance, and a light source.
```
Use the attached image as the identity and product reference. Keep {SUBJECT} exactly recognizable and completely unharmed: {LOCKED_DETAILS}.
SCENE: dark dramatic background with controlled flames behind the subject at a safe distance, glowing embers and sparks floating in the air, light smoke haze.
LIGHTING: warm orange-amber backlight and rim light from the fire, a subtle cooler fill on the front so the subject stays readable, high contrast.
ENVIRONMENT: {ENVIRONMENT_ADAPTATION}
COMPOSITION: subject in sharp focus in the foreground, flames soft and out of focus behind, strong silhouette separation.
QUALITY: photorealistic, cinematic, physically believable fire light on surfaces.
```
**A child in frame: no fire** — a warm distant bonfire glow, sparklers or golden sparks instead. Sport: strong energy,
low angle; grill food: fire under or behind, appetising. Never: the subject on fire or damaged, smoke hiding it.

## /arvoh — mysterious fog (the reference preset)

Mysterious and beautiful, **not horror**; the effect is part of the place, not a pasted overlay. Keeps identity, faces,
proportions, garment design, product geometry and colour, logos, labels, a car's model, a building's architecture.
```
Use the attached image as the identity and structure reference. Keep the main subject {SUBJECT} exactly recognizable: {LOCKED_DETAILS}.
Transform the scene into a sophisticated cinematic supernatural atmosphere.
ATMOSPHERE: layered volumetric fog with real depth — denser near the ground and in the background, thinner in front of the subject so the subject stays clear. Subtle spectral glow and faint translucent wisps drifting behind and around the subject, never covering it.
LIGHTING: one cool directional key light (moonlight blue-grey) shaping the subject, a soft rim light separating the subject from the fog, deep but readable shadows. Light must interact with the fog (visible light shafts) and respond correctly to each material {MATERIAL_NOTES}.
ENVIRONMENT: {ENVIRONMENT_ADAPTATION}
COMPOSITION: clear visual hierarchy, the subject is the brightest and sharpest element, controlled negative space, no clutter.
COLOR: desaturated cool palette with one subtle accent color taken from the subject.
QUALITY: art-directed cinematic still, photorealistic materials, physically believable reflections and shadows, high detail on the subject.
The supernatural effect must feel integrated into the physical scene, not like a transparent overlay.
```
By subject: a child → fairy-tale only (warm-cool fog, little stars), never horror; perfume → black wet surface, a spectral
reflection in the glass; shoes → low fog around them on dark concrete; food → fog only in the background; car → fog at
road level, headlight beams; logo → fog around it, the logo itself sharp. `kuch=past` = only fog and cool light (for
adverts). Never: skulls, blood, gore or creatures (always when a child is present), fog over the subject, every effect at
once.

## /multfilm — 3D animated film frame

An original stylised look, **never a named studio or franchise**. Keeps hair, the garment's design, colours and prints,
accessories, pose, the scene's idea; changes the render style, a little of the face's proportions, the background.
```
Use the attached image as the identity and outfit reference.
Recreate the scene as a high-quality 3D animated feature film frame (original stylized animation look, not any specific studio or franchise).
PRESERVE: hairstyle and hair color, outfit design, colors and prints, accessories, pose, and the overall scene idea. The character must be clearly recognizable as this subject.
STYLE: soft rounded 3D forms, expressive eyes, subsurface skin shading, detailed fabric textures, warm cinematic lighting with soft bounce light, gentle rim light.
ENVIRONMENT: {ENVIRONMENT_ADAPTATION} rendered in the same animated style, slightly magical and cozy.
COMPOSITION: character is the clear focus, shallow depth of field, clean background.
QUALITY: polished animated film render, rich color, no artifacts.
```
A product is never turned into a living character: it stays itself in an animated setting. Clashes with `/oyinchoq`.

## /oyinchoq — collectible toy in a box

It must look like a photo of **a real toy on a shop shelf**, not a cheap filter. Keeps the recognisable features (hair,
clothes, prints, accessories; a product's shape, colour and logo position); changes the material to vinyl, the
proportions to a figure's, the background to a box and a shelf.
```
Use the attached image as the only identity and design reference.
Transform the main subject into a premium collectible toy figure, photographed as a real physical product.
PRESERVE: the subject's recognizable features — hairstyle and hair color, outfit design, garment colors and prints, accessories, overall silhouette. For products: exact shape, color and logo placement.
TOY DESIGN: smooth matte vinyl, subtle visible part seams at joints, slightly stylized collectible proportions (head slightly larger), hand-painted look on small details, glossy eyes.
PACKAGING: the figure stands inside a clean cardboard display box with a clear plastic window, box art in colors harmonized with the subject's outfit, a small molded tray holding 2–3 miniature accessories related to the subject {ACCESSORIES}. Box title area: {BOX_TEXT_OR_EMPTY}.
SCENE: box on a toy store shelf or clean studio tabletop, soft key light from upper left, gentle reflections on the window, shallow depth of field.
QUALITY: photorealistic product photography of a physical toy, true-to-life plastic and cardboard materials.
```
`{BOX_TEXT_OR_EMPTY}`: 1–3 words if the person gave a name, else "leave the title area as a clean empty label". A product
gets no arms or legs; a car → a diecast model; more than four people → warn that details may be lost. Never: a generic
doll, another character, a real toy brand's logo, long or garbled box text.

## /storis — 9:16 format

`aspect_ratio: 9:16`; the subject between 20% and 80% of the height; the top 14% and bottom 20% free of anything
important (Instagram's interface covers them; the instagram-formats topic). A wide photo is never cropped: the setting is
extended naturally, the subject not shrunk. Block to add:
`FORMAT: vertical 9:16 composition for mobile stories. Keep the subject centered between 20% and 80% of the frame height.
Leave the top 14% and bottom 20% free of important details for interface and text overlay. Extend the environment
naturally to fill the vertical frame; do not stretch or crop the subject.`
A promotion's words (`/storis matn="-30%"`) are **never written by the model**: leave the space and put the words on top
afterwards as a card. Video: 9:16, 5 s, a push-in or a slow tilt up.

## Never, for every preset

- Another brand's logo, a resemblance to a famous person, a real person's face made into video without their consent.
- A child in frame: nothing frightening or dangerous.
- Long words in the picture: models break them; leave space and add the words on top.
- The product is the one the company sells, exactly as in its photo: a buyer must not come asking for something else.
