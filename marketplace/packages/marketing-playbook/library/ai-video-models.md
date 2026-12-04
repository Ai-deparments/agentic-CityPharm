---
title: AI video model prompts (Kling 3.0 and Seedance 2.5)
for: [smm, montage]
about: "Before a Kling 3.0 or Seedance 2.5 video: what each model can do, the order its prompt is written in (Kling's five layers, Seedance's seven blocks), the 15 s and 30 s timelines, dialogue, the templates and the three usual mistakes."
source: "Bobur's montajor agent (github.com/Bobur2050/montajor-agent): recipes/models/kling-3.0.md and seedance-2.5.md, from AI Creators Studio's public notes on Kuaishou's Kling 3.0 announcement (2026-02-05) and fal.ai's guide, and ByteDance Seed's Seedance 2.5 announcement (2026-07-31) and the Dreamina guide; adapted to creative:generate_video"
---
# AI video model prompts (Kling 3.0 and Seedance 2.5)

Read the matching part **before** writing a prompt for that model, and put the prompt into its structure. The realism
layers (ai-video-realism), the camera layer (camera-realism) and the story (story-craft) go inside these structures.
Which model and what it costs: `creative:get_cost(kind="video", model, seconds)` first; then
`creative:generate_video(prompt, seconds, model, start_image_url)`. The company's default video model is Seedance 2.5.
For other models the source is Higgsfield's own guidance for that model.

**Uzbek speech:** neither model speaks Uzbek. For an Uzbek advert generate the video **silent** ("No dialogue, no
voiceover") and add the voice separately (the ai-video-prompt topic, "Uzbek speech — choose the route first").

## Kling 3.0

What it can do: 15 seconds in one generation; up to 6 shots (multi-shot), each with its own prompt and duration; native
dialogue and lip-sync in English, Chinese, Japanese, Korean and Spanish only; 4K / 60 fps; a character kept across shots
through its elements.

### Five layers, in this order

Camera → Scene → Subject and action → Light and texture → Sound and emotion

1. **Camera** — shot size, movement, lens (it sets up the 3D space first).
2. **Scene** — place, time, weather, the main objects.
3. **Subject + action** — one main action per shot (one verb).
4. **Light + texture** — a real light source + grain, skin, fabric.
5. **Sound + emotion** — dialogue, ambience, mood.

The best length is 150–200 words; the model ignores the rest.

### A 15-second timeline (4 shots)

- Shot 1 (4 s) HOOK — a scroll-stopping visual, usually close or macro. Character and light are locked here.
- Shot 2 (4 s) CONTEXT — the frame opens: who, where, the problem. A new camera angle = a natural cut.
- Shot 3 (4 s) PROOF — the product works, or a reaction. Dialogue usually goes here.
- Shot 4 (3 s) END — the product clear in frame, the camera settles = the call to action (the logo and words are added
  on top later, never by the model).

Write each duration yourself: "(Duration: 4 seconds)". Two or three shots are the most stable; above four, shorten the
descriptions. Cuts need not be described — Kling makes them.

### Rules

- One shot = one verb ("walks" OR "turns", not both). Beats in sequence.
- Tie hands to an object: "her fingers hold the rim of the bowl", not "moves her hand". A hand in empty air = a
  hallucination.
- Always name the texture: film grain, skin pores, fabric folds, condensation. Without it — a plastic "AI face".
- Micro-movement brings a still frame to life: steam, hair in the wind, a flickering neon.
- Name the light source: not "dramatic light" but "warm light from the desk lamp on the left".
- The negative prompt in its own field, not inside the prompt.
- Motion intensity: 0.3 slow and delicate · 0.5 standard · 0.7–0.9 an action scene.

### Dialogue

- `[Character A: role, tone of voice]: "line"` — a distinct name and tone for each character.
- Action first, then the line. Tie the speaker visually.
- "Immediately," between two lines when the answer comes without a pause.
- A short line (6 words) lip-syncs better than a 15-word one.

### Template

```
Master Prompt: [the whole scene, characters, style, mood — 1-2 sentences]
Shot 1: [camera], [scene], [subject + one action], [light + texture], [sound]. (Duration: 4 seconds)
Shot 2: [camera changes], [action continues], [light kept], [sound]. (Duration: 4 seconds)
[Character A: role, tone]: "[short line]"
Shot 3: [camera], [result / reaction], [light], [sound]. (Duration: 4 seconds)
Shot 4: [final frame — the product clear], camera stops. (Duration: 3 seconds)
Negative prompt (separate): warped faces, extra fingers, sliding feet, plastic skin, text morphing, watermark
```

### The three usual mistakes

1. No durations. 2. Three actions in one shot. 3. Texture and light source left out (a plastic AI face).

## Seedance 2.5

What it can do: 30 seconds in one generation, one continuous shot; up to 50 references (30 images + 10 videos + 10
audio) in one generation; native audio made with the picture; timestamp editing (redo only the second that needs it).

### The formula

Subject + action/event + setting + visual style + camera + sound. Not every part is required: write only what you want
to control and the model fills the rest. Precision beats length.

### A 30-second timeline

- 0–5 s OPENING — lock the scene: who, where, what light, which reference. This precision stops the look from drifting
  in the next 25 s.
- 5–15 s DEVELOPMENT — one main arc of action. Never three actions at once.
- 15–25 s ESCALATION — a change: camera move, an insert, the product opening, a reaction.
- 25–30 s END — END STATE: write exactly where the last frame ends. Most prompts break here.

Rhythm: 3–4 important beats per 15 s are enough. For material to edit later the opposite: ask for many cuts (it is
footage, not a finished video).

### Seven blocks (rendered in this order)

1. INTENT — what this generation must achieve.
2. REFERENCES — a precise job for each file (@image1 = face, @image2 = clothes, @video1 = camera style).
3. SUBJECT + EVENT — who and what they do.
4. SETTING + STYLE — place, light, palette, optics.
5. CAMERA — shot, angle, movement, cuts.
6. SEQUENCE — beats with timestamps.
7. CONSTRAINTS — what must not change.

### Rules

- Turn feelings into behaviour: not "he is nervous" but "his shoulders tense, he glances at the door, he pauses before
  reaching for the handle".
- Write movement physically: direction, distance, speed, contact, reaction.
- Put a sound in the same timestamp as its event.
- Give every reference a role.
- Never change a repeated description: write one "character passport" and copy it.
- No long forbidden lists: find the mistake and fix only that instruction.

### Template

```
INTENT: [the result — what this video is for]
REFERENCES: @image1 = [role] | @image2 = [role] | @video1 = [role] | @audio1 = [role]
SUBJECT + EVENT: [who/what + the main event]
SETTING + STYLE: [place, time, light, colours, style, optics]
CAMERA: [shot size, angle, movement, cuts]
SEQUENCE:
 0–5s: [event] · [camera] · [sound]
 5–15s: [event] · [camera] · [sound]
 15–25s: [event] · [camera] · [sound]
 25–30s: [event] · [camera] · [sound]
END STATE: [exactly what is seen in the last frame]
CONSTRAINTS: [what must not change]
```

### The three usual mistakes

1. The whole story in one paragraph without timestamps. 2. References without a job. 3. No END STATE at all.

## On this platform

- References are public https links (`reference_urls`, `start_image_url`): the product's real photos, a person's face
  only with their consent or a generated one.
- No words, letters, prices or logos asked of the model: they go on top as cards afterwards (reels-edit).
- Each paid generation fits the day's budget; the opening shot first, the rest once it works.
