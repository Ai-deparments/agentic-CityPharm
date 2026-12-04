---
title: AI video and image prompts
for: [smm, montage]
about: "Prompts for Higgsfield videos and images: character and place cards, shot blocks, the Uzbek voice-over, chained clips."
source: "marketolog skills/content-maker/ai-video-prompt, adapted to Higgsfield on the platform"
---
# AI video and image prompts

SMM (Zubayr) writes the concept, the script and the prompts, generates them with Higgsfield and
publishes. For a video: first the script (topic `video-script`, detailed form), then the prompts here. Before every
prompt read topic `ai-video-realism` (the 8 layers and the AI-tells checklist).

## Main rules
- **The model knows nothing** — not the company, the product, the place, the character, the tone, nor that it should
  look real. What is not written comes out random: write everything precisely and repeat it in every shot.
- **All 8 realism layers** in every image and shot: capture story, camera and lens, light physics, texture,
  imperfections, colour, composition, affirmative constraints. Physics instead of result words ("beautiful",
  "cinematic", "professional lighting"); light and shadow must agree.
- **The product as the company confirmed it** (`knowledge:search`; its real photos as references): shape, colours,
  materials; never an invented feature.
- **Language**: the prompt in English inside a code block (never "fixed" into Uzbek); spoken lines in the content's
  language, in quotes, exactly; a one-line summary of each prompt in the person's language outside the block.
- A number or claim the company gave stays as given; unconfirmed → a one-line warning outside the prompt. Never invent.
- **One shot, one action.** A Higgsfield clip is 5–10 seconds.
- **No text in the picture**: AI breaks letters. Every prompt says "no text, no letters, no logos"; words, subtitles,
  logos, prices and labels are added afterwards from the real files.
- **Honesty**: never present an AI-made person as a real employee, customer or witness; a real person only from their
  own photos, with their consent. AI-made posts go out marked as such (`ai_generated: true` in `planner:schedule_post`;
  `social:publish_post` has no such flag, so tell the approver it is AI-made and add the network's AI label when
  publishing). No need to hide AI: "how we made it" + the result builds trust (topic `lesson-ai-content-reels`).

## Uzbek speech — choose the route first
AI video models do not speak Uzbek: pronunciation, stress and lips break. Choose in the brief and say it:
1. **Shots where the lips are not seen + voice-over** — the most reliable: hands, the product, a screen, from behind,
   from a distance; the voice recorded by a person or made with a voice tool, laid on in editing.
2. **Silent talking shots + separate voice + lip-sync** — `No speech, natural idle mouth` in the prompt, the voice made
   separately and matched afterwards with a lip-sync tool (outside the platform; only if the company has one).
3. **The generator speaks** — one short sentence, only in a language the model handles (never Uzbek), tested on one
   shot first.
Not specified → recommend route 1 (or 2) with a one-line reason.

## The answer (video)
1. **Brief** (the person's language): goal, total length, 9:16, number of clips (5–10 s each), the voice route, the
   references (product photos, a person's photos).
2. **Character card** — English, word for word in every shot, even with one shot: age, look ("Uzbek man, 30-35, short
   dark hair, light stubble"), clothes (colour, material), build, typical movements, skin and hair texture. With a
   reference: "keep the exact face and identity from the reference image". A real person: a face crop and a full-body
   crop as two references ("face from reference 1, outfit and body from reference 2"). One card per character.
3. **Location & light card** — English, in every shot: a precise place ("real small shop in Tashkent, white walls,
   wooden counter, window on the left"), the time of day, the light with its physics, the background (tidy but
   lived-in, 1–2 random objects), the colour (natural, slightly muted, true-to-life skin). No "studio", "CGI",
   "futuristic" or "hologram" unless needed — a real place convinces more.
4. **Shot blocks**, for example:

```
SHOT 2 — 5 s — 9:16 — starts from the last frame of SHOT 1
[Character card]
[Location & light card]
Capture: handheld phone video shot by a colleague, mid-conversation, not staged.
Camera: medium close-up, eye level, 35mm, focus on the eyes, subtle natural sway, slow push-in.
Light: soft daylight from the window on the left, wrapping his cheek, gentle shadow on the right side of the face.
Texture: visible pores, slight shine on the forehead, a few flyaway hairs, cotton shirt with natural creases.
Imperfections: horizon tilted ~1°, counter edge cut by the frame, mild motion blur on the hand.
Composition: subject slightly left of centre, shadow falls to the right (matches the light).
Action: he turns from the shelf to the camera and raises his eyebrows slightly.
No speech, natural idle mouth.
Sound: quiet shop ambience, distant street noise.
Keep: realistic video, true-to-life proportions, hands with five fingers, natural blinking.
Negative: no text, no logos, no watermark, no warped background, no flicker.
```
   Under it, in the person's language: "Clip 2: he turns from the shelf to the camera."
5. **Added in editing**: subtitles (style, highlighted words), on-screen text, the logo, a tool's logo when it is named,
   music (genre, below the voice), sound effects — each with its second. On-screen words as a text-layer spec: exact
   words, font family and weight, size, colour HEX, position, safe zones clear of the network's buttons and caption.
6. **Voice-over** (routes 1 and 2 — the answer is incomplete without it): the voice (male or female, age, accent, warm
   or formal), then for **every line**: the line, one main emotion, energy 1–10, tempo, pauses (where, how long), the
   stressed word. Natural: breath, a light smile between sentences, never flat. With a voice tool: stability
   medium-low, expressiveness medium, pauses by punctuation or `<break time="0.4s"/>` if supported; make each line 2–3
   times and pick the most natural; a misread Uzbek word → spell it closer to how it sounds. The words fit the clips
   (≈2 words a second).

## Making it with Higgsfield (SMM)
1. `creative:get_cost(kind, model, seconds)` first. The daily budget is a hard limit in code: plan clips and variants
   to fit it.
2. The most important shot (the opening) first; the rest only once it works.
3. Stills and start frames: `creative:generate_image(prompt, model, aspect_ratio, reference_urls)`; references = the
   product's real photos, a person's face and body crops (public https links).
4. Clips: `creative:generate_video(prompt, seconds, model, start_image_url)`, 5–10 s each. Clip 1 starts from an
   approved still when there is one. **Each next clip starts from the previous clip's last frame**: `start_image_url` =
   a public https link to a still of that frame; when no such still is at hand, generate one with the same cards
   showing exactly how the previous clip ended. Same cards, clothes and light in every clip — continuity breaks first
   on clothes and light.
5. `in_progress` → `creative:generation_status(request_id)` a little later.
6. 2–4 variants of a shot when the budget allows; pick the most real one by the AI-tells checklist and keep its link as
   the reference or start image for the next shots, so the character stays the same. A tell found → write that layer
   more precisely and generate again.
7. Check every result before sending it on. Then the usual way: the caption, then `social:publish_post` (say it is
   AI-made) or `planner:schedule_post` with `ai_generated: true`, each approved by a person.

## Image (poster, frame, thumbnail)
```
IMAGE — Instagram poster, 4:5 (1080×1350)
Capture: candid photo by a colleague during a real working day, not posed.
Subject: [who or what — the character card if any; the product exactly as in its reference photos]
Camera: [e.g. 35mm, eye level, focus on the face, shallow depth of field]
Light: [source, direction, quality, effect on the face]
Texture and imperfections: [2-4 natural imperfections]
Colour: natural, slightly muted, brand accent [HEX] only on [clothing or object]
Composition: [where the subject is; empty space for the headline, e.g. upper third empty, plain wall]; shadow consistent with the light
Keep: realistic photograph, true-to-life proportions, natural hands
Negative: no text, no letters, no logos, no watermark, no distorted hands or faces
```
The headline, supporting line, call to action, price and logo go on top afterwards as a text-layer spec (topic
`content-plan`, the poster brief). 2–4 variants; pick the most natural.

## Checks
1. All 8 layers in every shot; no result words; light and shadow agree?
2. Character and location cards identical in every shot, even a single one?
3. One action per shot, 5–10 s; each next clip starts from the previous one's end?
4. The voice route chosen; direction for every line; lines exact and in quotes; the company's numbers unchanged?
5. Affirmative constraints and a short negative list; no text, letters or logos asked of the model?
6. No fake person or fake result shown as real; marked as AI-made; the product as confirmed?
A correction ("make the prompt better") → a new version of the same prompt.
